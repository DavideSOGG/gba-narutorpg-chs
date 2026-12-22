from __future__ import annotations

import struct
from pathlib import Path

import pytest

import patch as rom_patch
from rom_profiles import PROFILES, REV1, profile_capacity


def _mapping() -> dict[str, dict[str, int]]:
    return {
        "你": {
            "mapping_key": 0xE5B4,
            "8x16": 0x300,
            "8x8": 0xE0,
        },
    }


def test_take_chars_skips_whitespace_marker_and_inactive_entries() -> None:
    data = [
        {"translation": " @　\n阿a", "skiped": False},
        {"translation": "乙", "skiped": True},
        {"translation": "", "skiped": False},
    ]
    assert rom_patch.take_chars(data) == sorted({"阿", "a"})


def test_encode_translation_spaces_marker_mapping_and_shift_jis() -> None:
    encoded = rom_patch.encode_translation_for_rom(" 　@你あ", _mapping())
    assert encoded == (
        b"\x81\x40" * 3
        + b"\xE5\xB4"
        + "あ".encode("shift_jis")
    )


def test_translation_to_fixed_length_trims_pads_and_truncates() -> None:
    assert rom_patch.translation_to_fixed_length("  你好  ", "ABCD") == "你好  "
    assert rom_patch.translation_to_fixed_length("你", "あ　") == "你　"
    assert rom_patch.translation_to_fixed_length("一二三四五", "ABC") == "一二三"


def test_validate_translations_rejects_overlong_active_text() -> None:
    rom_patch.validate_translations(
        [
            {"original": "AB", "translation": " 你 ", "offset": "0x1", "skiped": False},
            {"original": "A", "translation": "一二三", "offset": "0x2", "skiped": True},
            {"original": "A", "translation": "", "offset": "0x3", "skiped": False},
        ]
    )
    with pytest.raises(ValueError, match="must not exceed"):
        rom_patch.validate_translations(
            [{"original": "AB", "translation": "一二三", "offset": "0x10", "skiped": False}]
        )


def test_patch_translations_writes_aligned_bytes_before_slot_end() -> None:
    rom = bytearray([0xAA] * 0x20)
    entry = {
        "offset": "0x4",
        "original": "あい",
        "hex": "82A082A2",
        "translation": "你",
        "skiped": False,
    }
    written = rom_patch.patch_translations_to_rom(rom, [entry], _mapping())
    assert written == 1
    assert rom[4:8] == b"\xE5\xB4\x81\x40"
    assert rom[8] == 0xAA


def test_patch_translations_rejects_slot_overflow_and_out_of_bounds() -> None:
    mapping = _mapping()
    overflow = {
        "offset": "0x4",
        "original": "あい",
        "hex": "82A0",
        "translation": "你",
        "skiped": False,
    }
    with pytest.raises(ValueError, match="超出原文槽位"):
        rom_patch.patch_translations_to_rom(bytearray(0x20), [overflow], mapping)

    out_of_bounds = {
        "offset": "0x1F",
        "original": "あ",
        "hex": "82A0",
        "translation": "你",
        "skiped": False,
    }
    with pytest.raises(ValueError, match="文本写入越界"):
        rom_patch.patch_translations_to_rom(bytearray(0x20), [out_of_bounds], mapping)


class _FakeFace:
    def __init__(self, supported: set[int]) -> None:
        self.supported = supported

    def get_char_index(self, codepoint: int) -> int:
        return 1 if codepoint in self.supported else 0


def test_render_glyph_uses_fallback_then_reports_missing_codepoint() -> None:
    def render(face: _FakeFace, char: str) -> tuple[list[list[int]], int, int]:
        return [[ord(char)]], 1 if face.supported else 0, 1

    primary = _FakeFace({ord("甲")})
    fallback = _FakeFace({ord("乙")})
    assert rom_patch._render_glyph(render, primary, fallback, "甲", "8x16")[0] == [[ord("甲")]]
    assert rom_patch._render_glyph(render, primary, fallback, "乙", "8x16")[0] == [[ord("乙")]]
    with pytest.raises(ValueError, match="没有可用字形"):
        rom_patch._render_glyph(render, primary, fallback, "丙", "8x16")


def test_inject_fonts_writes_shared_mapping_keys_and_nonempty_glyphs() -> None:
    repo = Path(__file__).resolve().parents[1]
    font_8x8 = repo / "assets" / "fonts" / "fusion-pixel-8px-monospaced-zh_hans.ttf"
    font_8x16 = repo / "assets" / "fonts" / "MZPXorig.ttf"
    if not font_8x8.exists() or not font_8x16.exists():
        pytest.skip("font assets unavailable")

    profile = PROFILES[REV1]
    chars = ["你", "好", "β"]
    rom = bytearray(b"\xFF" * 0x800000)
    mapping = rom_patch.inject_fonts(
        rom,
        chars,
        profile,
        font_8x8,
        font_8x16,
        scale_8x16_mode="muzai12",
        fallback_font_path=font_8x16,
    )

    assert list(mapping) == chars
    for index, char in enumerate(chars):
        item = mapping[char]
        assert item["mapping_key"] == profile.mapping_key_start_8x16 + index
        assert item["8x16"] == profile.font_index_start_8x16 + index
        assert item["8x8"] == profile.font_index_start_8x8 + index

        key_16, index_16 = struct.unpack_from(
            "<HH", rom, profile.mapping_append_8x16 + index * 4
        )
        key_8, index_8 = struct.unpack_from(
            "<HH", rom, profile.mapping_append_8x8 + index * 4
        )
        assert key_16 == key_8 == item["mapping_key"]
        assert index_16 == item["8x16"]
        assert index_8 == item["8x8"]

        glyph_16 = rom[
            profile.font_entry_8x16 + index * 0x40 :
            profile.font_entry_8x16 + (index + 1) * 0x40
        ]
        glyph_8 = rom[
            profile.font_entry_8x8 + index * 0x20 :
            profile.font_entry_8x8 + (index + 1) * 0x20
        ]
        assert any(glyph_16)
        assert any(glyph_8)

    assert struct.unpack_from("<I", rom, profile.count_entry_8x16)[0] == profile.mapping_count_8x16 + 3
    assert struct.unpack_from("<I", rom, profile.count_entry_8x8)[0] == profile.mapping_count_8x8 + 3


def test_connect_stroke_fragments_bridges_only_once() -> None:
    mod = rom_patch._load_font_module("font_8x8", "8x8_font.py")
    tile = [[0] * 8 for _ in range(8)]
    guide = [[0] * 8 for _ in range(8)]
    for y in range(2, 6):
        tile[y][2] = 1
        tile[y][4] = 1
        guide[y][3] = 1
    guide[1][1] = 1

    result = mod.connect_stroke_fragments(tile, guide)

    assert result[3][3] == 1
    assert sum(map(sum, result)) == 9
    assert tile[3][3] == 0
    assert result[1][1] == 0


def test_render_8x8_connects_disconnected_strokes_with_9px_guide() -> None:
    repo = Path(__file__).resolve().parents[1]
    font_8x8 = repo / "assets" / "fonts" / "fusion-pixel-8px-monospaced-zh_hans.ttf"
    if not font_8x8.exists():
        pytest.skip("8x8 font asset unavailable")

    import freetype

    mod = rom_patch._load_font_module("font_8x8", "8x8_font.py")
    face = freetype.Face(str(font_8x8))
    px8, w8, h8 = mod.ft_render_mono(face, "续", px_size=8)
    px9, w9, h9 = mod.ft_render_mono(face, "续", px_size=9)
    tile8 = mod.px_to_tile_8x8(px8, w8, h8)
    tile9 = mod.px_to_tile_8x8(px9, w9, h9)
    expected = mod.connect_stroke_fragments(tile8, tile9)

    actual = rom_patch._render_8x8(["续"], font_8x8)

    assert expected != tile8
    assert actual == mod.tile01_to_gba4bpp(expected)


def test_render_8x8_applies_only_verified_title_glyph_refinements() -> None:
    repo = Path(__file__).resolve().parents[1]
    font_8x8 = repo / "assets" / "fonts" / "fusion-pixel-8px-monospaced-zh_hans.ttf"
    if not font_8x8.exists():
        pytest.skip("8x8 font asset unavailable")

    mod = rom_patch._load_font_module("font_8x8", "8x8_font.py")
    assert set(mod.REFINED_8X8_GLYPHS) == {"始", "删"}

    actual = rom_patch._render_8x8(["始", "删", "续"], font_8x8)
    for index, char in enumerate(("始", "删")):
        expected = mod.apply_refined_glyphs(
            [[0] * 8 for _ in range(8)], char
        )
        components = mod._component_ids_8x8(expected)
        assert max(map(max, components)) + 1 == 2
        assert actual[index * 0x20 : (index + 1) * 0x20] == mod.tile01_to_gba4bpp(
            expected
        )

    unchanged = rom_patch._render_8x8(["续"], font_8x8)
    assert actual[2 * 0x20 :] == unchanged


def test_inject_fonts_rejects_capacity_and_invalid_scale_mode() -> None:
    profile = PROFILES[REV1]
    too_many = ["x"] * (profile_capacity(profile) + 1)
    with pytest.raises(ValueError, match="最多容纳"):
        rom_patch.inject_fonts(bytearray(0x540000), too_many, profile, "unused.ttf", "unused.ttf")
    with pytest.raises(ValueError, match="未知的 8x16 渲染方式"):
        rom_patch.inject_fonts(bytearray(0x540000), [], profile, "unused.ttf", "unused.ttf", "bad")


def test_gray_to_8x16_keeps_baseline_and_coverage_threshold() -> None:
    mod = rom_patch._load_font_module("font_8x16", "8x16_font.py")

    low = mod.gray_to_8x16([[255, 255], [255, 255]], 2, 2, 0, 2, 16)
    assert low[12][0] == 1
    assert low[13][0] == 1
    assert low[0][0] == 0

    below = mod.gray_to_8x16([[100]], 1, 1, 0, 1, 16)
    above = mod.gray_to_8x16([[130]], 1, 1, 0, 1, 16)
    assert below[13][0] == 0
    assert above[13][0] == 1


def test_render_8x16_supports_variable_font_weight() -> None:
    repo = Path(__file__).resolve().parents[1]
    font = repo / "assets" / "fonts" / "SourceHanSansCN-VF.ttf"
    if not font.exists():
        pytest.skip("font asset unavailable")

    light = rom_patch._render_8x16(
        ["警", "鬱"], font, scale_8x16_mode="none", weight_8x16=250
    )
    regular = rom_patch._render_8x16(
        ["警", "鬱"], font, scale_8x16_mode="none", weight_8x16=400
    )
    assert len(light) == len(regular) == 2 * 64
    assert light != regular


def test_gray_to_8x16_supersampled_maps_area_to_output_rows() -> None:
    mod = rom_patch._load_font_module("font_8x16", "8x16_font.py")
    rows = [[255] * 8 for _ in range(4)]
    glyph = mod.gray_to_8x16_supersampled(rows, 8, 4, 0, 4, 32)
    assert glyph[12][0] == 1
    assert glyph[12][1] == 1
    assert glyph[13][0] == 1
    assert glyph[0][0] == 0


def test_blit_baseline_preserves_native_pixels_and_clips_to_cell() -> None:
    mod = rom_patch._load_font_module("font_8x16", "8x16_font.py")
    source = [[1, 0, 1], [0, 1, 0]]
    glyph = mod.blit_baseline(source, 3, 2, left=5, top=12, baseline=12)
    assert glyph[0][5:8] == [1, 0, 1]
    assert glyph[1][5:8] == [0, 1, 0]
    assert sum(sum(row) for row in glyph) == 3

    clipped = mod.blit_baseline([[1] * 4], 4, 1, left=7, top=2, baseline=12)
    assert clipped[10][7] == 1
    assert clipped[10][:7] == [0] * 7


def test_render_8x16_muzai12_renders_native_bitmap_glyphs() -> None:
    repo = Path(__file__).resolve().parents[1]
    font = repo / "assets" / "fonts" / "MZPXorig.ttf"
    if not font.exists():
        pytest.skip("font asset unavailable")
    rendered = rom_patch._render_8x16(["继", "续"], font)
    assert len(rendered) == 2 * 64
    assert any(rendered[:64])
    assert any(rendered[64:])
