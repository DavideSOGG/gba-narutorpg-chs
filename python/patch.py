"""Build a Simplified Chinese GBA ROM for supported Naruto RPG releases."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import struct
import sys
from pathlib import Path
from typing import Any, Callable

import click

SCRIPT_DIR = Path(__file__).resolve().parent.parent
PYTHON_DIR = Path(__file__).resolve().parent
for _module_dir in (SCRIPT_DIR, PYTHON_DIR):
    if str(_module_dir) not in sys.path:
        sys.path.insert(0, str(_module_dir))

from rom_profiles import (  # noqa: E402
    AUTO,
    GLYPH_BYTES_8X16,
    GLYPH_BYTES_8X8,
    MAPPING_ENTRY_BYTES,
    PROFILES,
    REV0,
    REV1,
    RomProfile,
    UnsupportedRomError,
    apply_memory_patches,
    build_memory_patches,
    load_json_prepatch,
    parse_offset,
    prepare_translations,
    profile_capacity,
    resolve_profile,
    validate_text_bank,
)

TRANSLATIONS_FILE_PATH = SCRIPT_DIR / "translate" / "translations.json"
PREPATCH_FILE_PATH = PYTHON_DIR / "prepatch.json"

FULL_WIDTH_SPACE = "\u3000"
# 半角/全角空格与文本保护标记 "@" 在 ROM 中都使用 Shift-JIS 的 0x8140。
SPACE_ROM_BYTES = bytes([0x81, 0x40])
MARKER_CHAR = "@"


def _load_font_module(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, PYTHON_DIR / "debug" / filename)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载字体模块：{filename}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _render_glyph(
    render: Callable[[Any, str], tuple[Any, ...]],
    primary: Any,
    fallback: Any | None,
    char: str,
    label: str,
) -> tuple[Any, ...]:
    faces = [primary]
    if fallback is not None:
        faces.append(fallback)
    for face in faces:
        if face.get_char_index(ord(char)) == 0:
            continue
        result = render(face, char)
        w, h = result[1], result[2]
        if w > 0 and h > 0:
            return result
    raise ValueError(f"{label} 主字体与回退字体都没有可用字形：{char!r} (U+{ord(char):04X})")


def _render_8x8(
    chars: list[str],
    font_path_8x8: str | Path,
    fallback_font_path: str | Path | None = None,
) -> bytes:
    mod = _load_font_module("font_8x8", "8x8_font.py")
    import freetype

    primary = freetype.Face(str(font_path_8x8))
    fallback = freetype.Face(str(fallback_font_path)) if fallback_font_path else None

    def render(face: Any, char: str) -> tuple[Any, ...]:
        return mod.ft_render_mono(face, char, px_size=8)

    def render_guide(face: Any, char: str) -> tuple[Any, ...]:
        return mod.ft_render_mono(face, char, px_size=9)

    out = bytearray()
    for char in chars:
        px, w, h = _render_glyph(render, primary, fallback, char, "8x8")
        tile = mod.px_to_tile_8x8(px, w, h)
        # 9px 字形只作为候选掩码，最终仍由 8px 字模和最小补笔规则决定。
        guide_px, guide_w, guide_h = _render_glyph(
            render_guide, primary, fallback, char, "8x8 参考字模"
        )
        guide_tile = mod.px_to_tile_8x8(guide_px, guide_w, guide_h)
        tile = mod.connect_stroke_fragments(tile, guide_tile)
        tile = mod.apply_refined_glyphs(tile, char)
        out += mod.tile01_to_gba4bpp(tile)
    return bytes(out)


def _render_8x16(
    chars: list[str],
    font_path_8x16: str | Path,
    scale_8x16_mode: str = "muzai12",
    fallback_font_path: str | Path | None = None,
    weight_8x16: int = 250,
) -> bytes:
    """渲染 8x16 字模。

    muzai12（默认）：MuzaiPixel k8x12 以原生 12px 单色点阵渲染，按基线放入 8x16；
    bitmap：16px 原生点阵字模居中后横向 OR 压缩为 8x16（适用于 16x16 点阵字体）；
    none：矢量字体 32px 灰度栅格化后按 4x2 区域覆盖度降采样，并保留字体基线；
    scale/pad：旧版 8x12 像素字体兼容路径。
    """
    mod = _load_font_module("font_8x16", "8x16_font.py")
    import freetype

    primary = freetype.Face(str(font_path_8x16))
    fallback = freetype.Face(str(fallback_font_path)) if fallback_font_path else None
    for face in (primary, fallback):
        if face is not None and face.has_multiple_masters:
            try:
                face.set_var_design_coords([weight_8x16], reset=False)
            except freetype.FT_Exception as exc:
                raise ValueError(f"无法为 8x16 可变字体设置字重 {weight_8x16}：{exc}") from exc
    use_muzai12 = scale_8x16_mode == "muzai12"
    use_8x12 = scale_8x16_mode in ("scale", "pad")
    use_bitmap16 = scale_8x16_mode == "bitmap"

    def render(face: Any, char: str) -> tuple[Any, ...]:
        if use_muzai12:
            return mod.ft_render_mono_metrics(face, char, px_size=12)
        if use_8x12:
            return mod.ft_render_mono(face, char, cell_size=(8, 12))
        if use_bitmap16:
            return mod.ft_render_mono(face, char, px_size=16)
        return mod.ft_render_gray(face, char, px_size=32)

    out = bytearray()
    for char in chars:
        result = _render_glyph(render, primary, fallback, char, "8x16")
        if use_muzai12:
            px, w, h, left, top, _advance = result
            glyph_8x16 = mod.blit_baseline(px, w, h, left, top, baseline=12)
        elif use_8x12:
            px, w, h = result[:3]
            glyph_8x12 = mod.blit_center(px, w, h, 8, 12)
            if scale_8x16_mode == "scale":
                glyph_8x16 = mod.scale_8x12_to_8x16(glyph_8x12)
            else:
                glyph_8x16 = mod.pad_8x12_to_8x16(glyph_8x12)
        elif use_bitmap16:
            px, w, h = result[:3]
            canvas16 = mod.blit_center(px, w, h, 16, 16)
            glyph_8x16 = mod.compress_16w_to_8w(canvas16, mode="or")
        else:
            rows, w, h, left, top, advance = result
            glyph_8x16 = mod.gray_to_8x16_supersampled(rows, w, h, left, top, advance)
        out += mod.glyph8x16_to_gba4bpp(glyph_8x16)
    return bytes(out)


def _check_region(
    rom_length: int,
    offset: int,
    size: int,
    label: str,
) -> None:
    if offset < 0 or size < 0 or offset + size > rom_length:
        raise ValueError(
            f"{label} 超出 ROM 范围：0x{max(offset, 0):X}+0x{max(size, 0):X}"
        )


def inject_fonts(
    rom_data: bytearray,
    chars: list[str],
    profile: RomProfile,
    font_path_8x8: str | Path,
    font_path_8x16: str | Path,
    scale_8x16_mode: str = "muzai12",
    fallback_font_path: str | Path | None = None,
    weight_8x16: int = 250,
) -> dict[str, dict[str, Any]]:
    """
    向 ROM 注入 8x8/8x16 字模、扩展 mapping 与字符数，并返回字符位置表。

    所有写入先在内存中完成；缺字、容量不足或越界都会在写盘前抛错。
    """
    if scale_8x16_mode not in ("muzai12", "none", "scale", "pad", "bitmap"):
        raise ValueError(f"未知的 8x16 渲染方式：{scale_8x16_mode}")

    count = len(chars)
    capacity = profile_capacity(profile)
    if count > capacity:
        raise ValueError(
            f"需要写入 {count} 个新字模，但 {profile.label} 的空闲区最多容纳 {capacity} 个"
        )

    mapping: dict[str, dict[str, Any]] = {}
    for index, char in enumerate(chars):
        mapping[char] = {
            "mapping_key": profile.mapping_key_start_8x16 + index,
            "8x16": profile.font_index_start_8x16 + index,
            "8x8": profile.font_index_start_8x8 + index,
            "8x8font_entry": profile.font_entry_8x8 + index * GLYPH_BYTES_8X8,
            "8x16font_entry": profile.font_entry_8x16 + index * GLYPH_BYTES_8X16,
        }

    data_8x8 = _render_8x8(chars, font_path_8x8, fallback_font_path)
    data_8x16 = _render_8x16(
        chars,
        font_path_8x16,
        scale_8x16_mode=scale_8x16_mode,
        fallback_font_path=fallback_font_path,
        weight_8x16=weight_8x16,
    )

    rom_length = len(rom_data)
    _check_region(rom_length, profile.font_entry_8x8, len(data_8x8), "8x8 字模区")
    _check_region(rom_length, profile.font_entry_8x16, len(data_8x16), "8x16 字模区")
    _check_region(
        rom_length,
        profile.mapping_append_8x8,
        count * MAPPING_ENTRY_BYTES,
        "8x8 映射表扩展区",
    )
    _check_region(
        rom_length,
        profile.mapping_append_8x16,
        count * MAPPING_ENTRY_BYTES,
        "8x16 映射表扩展区",
    )
    _check_region(rom_length, profile.count_entry_8x8, 4, "8x8 字符数")
    _check_region(rom_length, profile.count_entry_8x16, 4, "8x16 字符数")

    start = profile.font_entry_8x8
    rom_data[start : start + len(data_8x8)] = data_8x8
    start = profile.font_entry_8x16
    rom_data[start : start + len(data_8x16)] = data_8x16

    for index in range(count):
        # A text slot is reused by both lookup routines. Both tables therefore
        # need the same external key; only the pointed-to glyph index differs.
        mapping_key = profile.mapping_key_start_8x16 + index
        struct.pack_into(
            "<HH",
            rom_data,
            profile.mapping_append_8x16 + index * MAPPING_ENTRY_BYTES,
            mapping_key & 0xFFFF,
            (profile.font_index_start_8x16 + index) & 0xFFFF,
        )
        struct.pack_into(
            "<HH",
            rom_data,
            profile.mapping_append_8x8 + index * MAPPING_ENTRY_BYTES,
            mapping_key & 0xFFFF,
            (profile.font_index_start_8x8 + index) & 0xFFFF,
        )

    struct.pack_into(
        "<I",
        rom_data,
        profile.count_entry_8x8,
        (profile.mapping_count_8x8 + count) & 0xFFFFFFFF,
    )
    struct.pack_into(
        "<I",
        rom_data,
        profile.count_entry_8x16,
        (profile.mapping_count_8x16 + count) & 0xFFFFFFFF,
    )
    return mapping


def load_translations(path: str | Path = TRANSLATIONS_FILE_PATH) -> list[dict[str, Any]]:
    with open(path, "rb") as handle:
        data = json.load(handle)
    if not isinstance(data, list):
        raise ValueError("translations.json 顶层应为数组")
    return data


def _parse_offset(offset: str | int) -> int:
    return parse_offset(offset)


def take_chars(data: list[dict[str, Any]]) -> list[str]:
    """收集需要新字模的字符；空格与控制标记使用 ROM 既有编码，不占字模。"""
    chars: set[str] = set()
    for entry in data:
        if entry.get("skiped") or not entry.get("translation"):
            continue
        for char in entry["translation"]:
            if char == MARKER_CHAR or char.isspace() or not char.isprintable():
                continue
            chars.add(char)
    return sorted(chars)


def _encode_char_for_rom(char: str, mapping: dict[str, dict[str, Any]]) -> bytes:
    """将单个字符编码为 2 字节；空格与保护标记 "@" 均为 0x8140。"""
    if char in (" ", FULL_WIDTH_SPACE, MARKER_CHAR):
        return SPACE_ROM_BYTES
    if char in mapping:
        key = mapping[char]["mapping_key"] & 0xFFFF
        return struct.pack(">H", key)
    # 未翻译的日文等保留字符回退到 Shift-JIS。
    return char.encode("shift_jis", errors="replace")[:2].ljust(2, b"\x00")


def encode_translation_for_rom(
    text: str,
    mapping: dict[str, dict[str, Any]],
) -> bytes:
    out = bytearray()
    for char in text:
        out += _encode_char_for_rom(char, mapping)
    return bytes(out)


def translation_to_fixed_length(translation: str, original: str) -> str:
    """按原文定长对齐译文：去掉首尾空白后不足补空格，过长截断。"""
    original_length = len(original)
    text = (translation or "").strip()
    if len(text) >= original_length:
        return text[:original_length]
    pad_char = (
        FULL_WIDTH_SPACE
        if (original.endswith(FULL_WIDTH_SPACE) or FULL_WIDTH_SPACE in original[-10:])
        else " "
    )
    return text + pad_char * (original_length - len(text))


def validate_translations(data: list[dict[str, Any]]) -> None:
    """校验去掉对齐空白后的译文不超过原文槽位长度。"""
    for entry in data:
        if entry.get("skiped") or not entry.get("translation"):
            continue
        original = entry["original"]
        translation = entry["translation"].strip()
        if len(translation) > len(original):
            raise ValueError(
                f"translation length ({len(translation)}) must not exceed "
                f"original length ({len(original)}), offset: {entry['offset']}"
            )


def patch_translations_to_rom(
    rom_data: bytearray,
    data: list[dict[str, Any]],
    mapping: dict[str, dict[str, Any]],
) -> int:
    """用 mapping 编码译文并写回 ROM，返回成功写入的条目数。"""
    written = 0
    for entry in data:
        if entry.get("skiped"):
            continue
        translation = entry.get("translation", "")
        if not translation:
            continue
        original = entry.get("original", "")
        aligned = translation_to_fixed_length(translation, original)
        encoded = encode_translation_for_rom(aligned, mapping)
        offset = _parse_offset(entry["offset"])
        slot_length = len(bytes.fromhex(entry["hex"])) if entry.get("hex") else len(encoded)
        if len(encoded) > slot_length:
            raise ValueError(
                f"编码后文本超出原文槽位：0x{offset:X} "
                f"({len(encoded)} > {slot_length} 字节)"
            )
        if offset < 0 or offset + slot_length > len(rom_data):
            raise ValueError(f"文本写入越界：0x{offset:X}+{slot_length}")
        rom_data[offset : offset + len(encoded)] = encoded
        written += 1
    return written


@click.command(help="校验译文并向 ROM 注入扩展字模与映射，支持日版 Rev 0 / Rev 1")
@click.argument("rom_path", type=click.Path(exists=True, path_type=Path))
@click.argument("font_8x8", type=click.Path(exists=True, path_type=Path))
@click.argument("font_8x16", type=click.Path(exists=True, path_type=Path), required=False)
@click.option(
    "--out-rom",
    "-o",
    type=click.Path(path_type=Path),
    help="输出到此 ROM 文件；不指定则原地修改输入 ROM",
)
@click.option(
    "--out-mapping",
    "-m",
    type=click.Path(path_type=Path),
    help="将字符→位置 dict 写入此 JSON 文件",
)
@click.option(
    "--8x16-scale",
    "scale_8x16",
    type=click.Choice(["muzai12", "bitmap", "none", "scale", "pad"], case_sensitive=False),
    default="muzai12",
    show_default=True,
    help="8x16 字模方式：muzai12=12px 原生单色点阵按基线放入 8x16（推荐，配合随仓库的 MuzaiPixel MZPXorig.ttf）；bitmap=16px 原生点阵横向 OR 压缩（适合 Unifont 等 16px 字体）；none=矢量字体 32px 超采样；scale/pad=旧版 8x12 压缩兼容路径",
)
@click.option(
    "--8x16-weight",
    "weight_8x16",
    type=click.IntRange(100, 900),
    default=250,
    show_default=True,
    help="仅 --8x16-scale none 时生效：矢量可变字体的 wght 字重，默认 250 配合 32px 超采样；对静态点阵字体无效",
)
@click.option(
    "--version",
    "version",
    type=click.Choice([AUTO, REV0, REV1], case_sensitive=False),
    default=AUTO,
    show_default=True,
    help="目标 ROM 版本；auto 根据 SHA-256 自动识别",
)
@click.option(
    "--fallback-font",
    "fallback_font",
    type=click.Path(exists=True, path_type=Path),
    default=None,
    help="主字体缺字时使用的回退 TTF（8x8 与 8x16 共用）",
)
def main(
    rom_path: Path,
    font_8x8: Path,
    font_8x16: Path | None,
    out_rom: Path | None,
    out_mapping: Path | None,
    scale_8x16: str,
    weight_8x16: int,
    version: str,
    fallback_font: Path | None,
) -> None:
    source_rom = rom_path.read_bytes()
    try:
        profile_id = resolve_profile(version, source_rom)
    except UnsupportedRomError as exc:
        raise click.ClickException(str(exc)) from exc
    profile = PROFILES[profile_id]

    font_16 = font_8x16 if font_8x16 is not None else font_8x8
    if font_8x16 is None:
        click.echo("未指定 8x16 字体，8x8 与 8x16 使用同一字体")
    click.echo(f"ROM 版本：{profile.label} [{profile_id}]")
    click.echo(f"源 ROM SHA-256：{hashlib.sha256(source_rom).hexdigest()}")
    if scale_8x16 == "muzai12":
        click.echo("8x16 字模：MuzaiPixel 原生 12px 单色点阵，按基线放入 8x16")
    elif scale_8x16 == "bitmap":
        click.echo("8x16 字模：16px 原生点阵居中后横向 OR 压缩为 8x16")
    elif scale_8x16 == "none":
        click.echo(f"8x16 字模：矢量字体 32px 超采样，wght={weight_8x16}")
    else:
        click.echo(
            f"8x16 字模：先 12px 渲染为 8x12，再"
            f"{'缩放' if scale_8x16 == 'scale' else '填充'}到 8x16"
        )
    if fallback_font is not None:
        click.echo(f"缺字回退字体：{fallback_font}")

    try:
        upstream_prepatch = load_json_prepatch(PREPATCH_FILE_PATH)
        memory_patches = build_memory_patches(profile_id, source_rom, upstream_prepatch)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc

    data = load_translations()
    prepared = prepare_translations(profile_id, data)
    try:
        validate_translations(prepared)
        active = validate_text_bank(source_rom, prepared)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc

    chars = take_chars(prepared)
    click.echo(
        f"有效译文：{len(active)} 条；新增字模：{len(chars)} 个"
        f"（容量 {profile_capacity(profile)}）"
    )

    patched = bytearray(source_rom)
    try:
        apply_memory_patches(patched, memory_patches)
        mapping = inject_fonts(
            patched,
            chars,
            profile,
            font_8x8,
            font_16,
            scale_8x16_mode=scale_8x16,
            fallback_font_path=fallback_font,
            weight_8x16=weight_8x16,
        )
        written = patch_translations_to_rom(patched, prepared, mapping)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc

    target_rom = out_rom if out_rom is not None else rom_path
    try:
        target_rom.write_bytes(patched)
    except OSError as exc:
        raise click.ClickException(f"写入 {target_rom} 失败：{exc}") from exc

    click.echo(f"已应用 {len(memory_patches)} 处版本适配/预制补丁到内存镜像")
    click.echo("已注入 8x8/8x16 字模、映射表扩展与字符数")
    click.echo(f"已写回 {written} 条译文")
    click.echo(
        f"输出：{target_rom}（{len(patched)} 字节，"
        f"SHA-256 {hashlib.sha256(patched).hexdigest()}）"
    )

    if out_mapping is not None:
        out_mapping.write_text(
            json.dumps(mapping, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        click.echo(f"字符位置 dict 已写入 {out_mapping}")


if __name__ == "__main__":
    main()
