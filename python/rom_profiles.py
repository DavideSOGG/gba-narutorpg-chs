from __future__ import annotations

import hashlib
import json
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence


REV0 = "rev0"
REV1 = "rev1"
AUTO = "auto"


class UnsupportedRomError(ValueError):
    """Raised when a ROM does not match a supported release."""


@dataclass(frozen=True)
class RomProfile:
    id: str
    label: str
    sha256: str
    md5: str
    mapping_key_start_8x16: int
    mapping_append_8x16: int
    mapping_append_8x8: int
    mapping_count_8x16: int
    mapping_count_8x8: int
    font_index_start_8x16: int
    font_index_start_8x8: int
    font_entry_8x16: int
    font_entry_8x8: int
    count_entry_8x16: int
    count_entry_8x8: int


PROFILES: dict[str, RomProfile] = {
    REV0: RomProfile(
        id=REV0,
        label="Japan Rev 0",
        sha256="df4c388a4f900b9a1eca038db591533864d9dbb98c00f41ad076b5b55c877538",
        md5="edebadbee7e89aede8bdf6d245580085",
        mapping_key_start_8x16=0xE5B0,
        mapping_append_8x16=0x4EB6CC,
        mapping_append_8x8=0x61639C,
        mapping_count_8x16=0x2BB,
        mapping_count_8x8=0xCA,
        font_index_start_8x16=0x300,
        font_index_start_8x8=0xE0,
        font_entry_8x16=0x508900,
        font_entry_8x8=0x4B4900,
        count_entry_8x16=0x4EAB04,
        count_entry_8x8=0x616058,
    ),
    REV1: RomProfile(
        id=REV1,
        label="Japan Rev 1",
        sha256="8b38c03b9b4e5caafc5421429ba1072228a172fc54a4833731f3ea8d417e1e80",
        md5="064b4a2a29134a638f4d38f3c3fd4b98",
        # Rev 1 adds key 0xE5B3 (index 699). New keys must follow it.
        mapping_key_start_8x16=0xE5B4,
        mapping_append_8x16=0x4EB6D0,
        mapping_append_8x8=0x61639C,
        mapping_count_8x16=0x2BB,
        mapping_count_8x8=0xCA,
        font_index_start_8x16=0x300,
        font_index_start_8x8=0xE0,
        font_entry_8x16=0x508900,
        font_entry_8x8=0x4B4900,
        count_entry_8x16=0x4EAB04,
        count_entry_8x8=0x616058,
    ),
}


@dataclass(frozen=True)
class MemoryPatch:
    offset: int
    data: bytes
    label: str

    @property
    def end(self) -> int:
        return self.offset + len(self.data)


# Rev 1 source regions and the shared free-space layout used by the patch.
REV1_FONT_BANK_8X16_SOURCE = 0xD31EC
REV1_FONT_BANK_8X8_SOURCE = 0xDF1EC
REV1_MAPPING_TABLE_8X16_SOURCE = 0x47650C
REV1_MAPPING_TABLE_8X8_SOURCE = 0x477000

REV1_FONT_BANK_8X16_SIZE = 0xC000
REV1_FONT_BANK_8X8_SIZE = 0x1C00
REV1_MAPPING_TABLE_8X16_SIZE = 0xAF0
REV1_MAPPING_TABLE_8X8_SIZE = 0x32C

NEW_FONT_BANK_8X16 = 0x4FC900
NEW_FONT_BANK_8X8 = 0x4B2D00
NEW_MAPPING_TABLE_8X16 = 0x4EABE0
NEW_MAPPING_TABLE_8X8 = 0x616070
NEW_LOOKUP_8X16 = 0x4EAAC0
NEW_LOOKUP_8X8 = 0x615FC0

# End of the shared free-space layout used for appended mapping entries and
# glyphs. Both releases leave the same amount of room here.
MAPPING_END_8X16 = 0x4ED884
FONT_END_8X16 = 0x52A440
MAPPING_END_8X8 = 0x618550
FONT_END_8X8 = 0x4C56A0

GLYPH_BYTES_8X8 = 0x20
GLYPH_BYTES_8X16 = 0x40
MAPPING_ENTRY_BYTES = 4

REV1_LOOKUP_8X16 = 0x5D888
REV1_LOOKUP_8X8 = 0x5D920
REV1_FONT_POINTER_8X16 = (0x5B8F4, 0x5B928)
REV1_FONT_POINTER_8X8 = (0x5B970, 0x5B9A4)

REV1_LOOKUP_PREFIX = bytes.fromhex("f0b557464e464546e0b40178090244780c430025")
REV1_FONT_POINTER_8X16_VALUE = 0x080D31EC
REV1_FONT_POINTER_8X8_VALUE = 0x080DF1EC

# The upstream lookup hooks already point their main binary-search literal at
# the relocated table, but their final endpoint check still contains the Rev 0
# value-table address. Rev 1 must relocate that literal as well.
REV0_HOOK_VALUE_POINTER_8X16 = 0x08476412
REV0_HOOK_VALUE_POINTER_8X8 = 0x08476F02

# Title-screen BG palette bank 0, colour 5 is the unselected menu text grey.
# 0x5AD6 is (22, 22, 22) in GBA BGR555 (~#B5B5B5, 2.1:1 on white, too faint
# for dense 8x8 Chinese glyphs). 0x35AD is (13, 13, 13) (~#6B6B6B, ~5.3:1).
REV1_TITLE_DIM_TEXT_PALETTE = 0xD0618
REV1_TITLE_DIM_TEXT_ORIGINAL = 0x5AD6
REV1_TITLE_DIM_TEXT_IMPROVED = 0x35AD


# Rev 1 rewrote seven source strings while keeping the same text bank layout.
REV1_CHANGED_ORIGINALS: dict[int, str] = {
    0x70FC4: "これでキミもナイス・ガイだ！",
    0x74FBC: "きかい蟲・毒",
    0x74FCC: "きかい蟲・金しばり",
    0x74FE0: "きかい蟲・術ふうじ",
    0x74FF4: "きかい蟲・すいみん",
    0x75008: "きかい蟲・くらやみ",
    0x75118: "砂瀑送葬（さばくそうそう）",
}


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def md5_file(path: str | Path) -> str:
    digest = hashlib.md5()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def detect_profile(rom_data: bytes) -> str:
    digest = hashlib.sha256(rom_data).hexdigest()
    for profile_id, profile in PROFILES.items():
        if digest == profile.sha256:
            return profile_id
    raise UnsupportedRomError(
        "Unsupported ROM (SHA-256 "
        f"{digest}). Supported: "
        + ", ".join(f"{p.label} [{p.sha256}]" for p in PROFILES.values())
    )


def resolve_profile(requested: str, rom_data: bytes) -> str:
    """Resolve ``--version`` and verify the requested release's hash."""
    key = requested.lower()
    if key == AUTO:
        return detect_profile(rom_data)
    if key not in PROFILES:
        raise UnsupportedRomError(
            f"Unknown profile {requested!r}; expected {AUTO}, "
            + " or ".join(PROFILES)
        )
    profile = PROFILES[key]
    digest = hashlib.sha256(rom_data).hexdigest()
    if digest != profile.sha256:
        raise UnsupportedRomError(
            f"ROM SHA-256 mismatch for {profile.label}: got {digest}, "
            f"expected {profile.sha256}"
        )
    return key


def profile_capacity(profile: RomProfile) -> int:
    """Maximum number of appended glyphs that fits in the free-space layout."""
    limits = (
        (MAPPING_END_8X16 - profile.mapping_append_8x16) // MAPPING_ENTRY_BYTES,
        (MAPPING_END_8X8 - profile.mapping_append_8x8) // MAPPING_ENTRY_BYTES,
        (FONT_END_8X16 - profile.font_entry_8x16) // GLYPH_BYTES_8X16,
        (FONT_END_8X8 - profile.font_entry_8x8) // GLYPH_BYTES_8X8,
    )
    return min(limits)


def parse_offset(value: str | int) -> int:
    if isinstance(value, int):
        return value
    text = value.strip()
    if text.lower().startswith("0x"):
        return int(text, 16)
    return int(text, 10)


def load_json_prepatch(path: str | Path) -> list[MemoryPatch]:
    items = json.loads(Path(path).read_text(encoding="utf-8"))
    return [
        MemoryPatch(
            offset=parse_offset(item["pos"]),
            data=bytes(item["bytes"]),
            label=f"prepatch@0x{parse_offset(item['pos']):X}",
        )
        for item in items
    ]


def _find_patch(entries: Sequence[MemoryPatch], offset: int) -> MemoryPatch:
    for entry in entries:
        if entry.offset == offset:
            return entry
    raise ValueError(f"Missing prepatch entry at 0x{offset:X}")


def _require_free(rom_data: bytes, offset: int, size: int, label: str) -> None:
    if offset < 0 or offset + size > len(rom_data):
        raise ValueError(f"{label} is outside the ROM")
    region = rom_data[offset : offset + size]
    if any(byte != 0xFF for byte in region):
        raise ValueError(f"{label} target 0x{offset:X}..0x{offset + size:X} is not free space")


def _read_u32(rom_data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", rom_data, offset)[0]


def _write_u32_patch(offset: int, value: int, label: str) -> MemoryPatch:
    return MemoryPatch(offset=offset, data=struct.pack("<I", value), label=label)


def _veneer(target_thumb_address: int) -> bytes:
    return b"\x00\x4b\x18\x47" + struct.pack("<I", target_thumb_address)


def _rewrite_hook_pointer(hook: bytes, old: int, new: int, label: str) -> bytes:
    pattern = struct.pack("<I", old)
    if hook.count(pattern) != 1:
        raise ValueError(f"{label}: expected one stale pointer 0x{old:08X}")
    return hook.replace(pattern, struct.pack("<I", new))


def _validate_rev1_sources(rom_data: bytes) -> None:
    for offset in REV1_FONT_POINTER_8X16:
        if _read_u32(rom_data, offset) != REV1_FONT_POINTER_8X16_VALUE:
            raise ValueError(f"Unexpected Rev 1 8x16 font pointer at 0x{offset:X}")
    for offset in REV1_FONT_POINTER_8X8:
        if _read_u32(rom_data, offset) != REV1_FONT_POINTER_8X8_VALUE:
            raise ValueError(f"Unexpected Rev 1 8x8 font pointer at 0x{offset:X}")
    for offset in (REV1_LOOKUP_8X16, REV1_LOOKUP_8X8):
        if rom_data[offset : offset + len(REV1_LOOKUP_PREFIX)] != REV1_LOOKUP_PREFIX:
            raise ValueError(f"Unexpected Rev 1 lookup function at 0x{offset:X}")
    title_grey = struct.unpack_from("<H", rom_data, REV1_TITLE_DIM_TEXT_PALETTE)[0]
    if title_grey != REV1_TITLE_DIM_TEXT_ORIGINAL:
        raise ValueError(
            "Unexpected Rev 1 title text palette at "
            f"0x{REV1_TITLE_DIM_TEXT_PALETTE:X}: 0x{title_grey:04X}"
        )


def build_memory_patches(
    profile_id: str,
    rom_data: bytes,
    upstream_prepatch: Sequence[MemoryPatch],
) -> list[MemoryPatch]:
    """Return ROM writes needed before font/text injection."""
    if profile_id == REV0:
        return list(upstream_prepatch)
    if profile_id != REV1:
        raise ValueError(f"Unknown profile: {profile_id}")

    _validate_rev1_sources(rom_data)

    hook_8x16 = _find_patch(upstream_prepatch, NEW_LOOKUP_8X16).data
    hook_8x8 = _find_patch(upstream_prepatch, NEW_LOOKUP_8X8).data
    hook_8x16 = _rewrite_hook_pointer(
        hook_8x16,
        REV0_HOOK_VALUE_POINTER_8X16,
        0x08000000 | (NEW_MAPPING_TABLE_8X16 + 2),
        "Rev 1 8x16 lookup",
    )
    hook_8x8 = _rewrite_hook_pointer(
        hook_8x8,
        REV0_HOOK_VALUE_POINTER_8X8,
        0x08000000 | (NEW_MAPPING_TABLE_8X8 + 2),
        "Rev 1 8x8 lookup",
    )

    _require_free(rom_data, NEW_LOOKUP_8X16, len(hook_8x16), "Rev 1 8x16 lookup")
    _require_free(rom_data, NEW_MAPPING_TABLE_8X16, REV1_MAPPING_TABLE_8X16_SIZE, "Rev 1 8x16 mapping")
    _require_free(rom_data, NEW_FONT_BANK_8X16, REV1_FONT_BANK_8X16_SIZE, "Rev 1 8x16 font bank")
    _require_free(
        rom_data,
        NEW_FONT_BANK_8X16 + REV1_FONT_BANK_8X16_SIZE,
        FONT_END_8X16 - (NEW_FONT_BANK_8X16 + REV1_FONT_BANK_8X16_SIZE),
        "Rev 1 8x16 expanded font bank",
    )
    _require_free(
        rom_data,
        NEW_MAPPING_TABLE_8X16 + REV1_MAPPING_TABLE_8X16_SIZE,
        MAPPING_END_8X16 - (NEW_MAPPING_TABLE_8X16 + REV1_MAPPING_TABLE_8X16_SIZE),
        "Rev 1 8x16 expanded mapping",
    )
    _require_free(rom_data, NEW_LOOKUP_8X8, len(hook_8x8), "Rev 1 8x8 lookup")
    _require_free(rom_data, NEW_MAPPING_TABLE_8X8, REV1_MAPPING_TABLE_8X8_SIZE, "Rev 1 8x8 mapping")
    _require_free(rom_data, NEW_FONT_BANK_8X8, REV1_FONT_BANK_8X8_SIZE, "Rev 1 8x8 font bank")
    _require_free(
        rom_data,
        NEW_FONT_BANK_8X8 + REV1_FONT_BANK_8X8_SIZE,
        FONT_END_8X8 - (NEW_FONT_BANK_8X8 + REV1_FONT_BANK_8X8_SIZE),
        "Rev 1 8x8 expanded font bank",
    )
    _require_free(
        rom_data,
        NEW_MAPPING_TABLE_8X8 + REV1_MAPPING_TABLE_8X8_SIZE,
        MAPPING_END_8X8 - (NEW_MAPPING_TABLE_8X8 + REV1_MAPPING_TABLE_8X8_SIZE),
        "Rev 1 8x8 expanded mapping",
    )

    return [
        MemoryPatch(
            REV1_TITLE_DIM_TEXT_PALETTE,
            struct.pack("<H", REV1_TITLE_DIM_TEXT_IMPROVED),
            "Rev 1 title unselected text contrast",
        ),
        *(
            _write_u32_patch(offset, 0x08000000 | NEW_FONT_BANK_8X16, "Rev 1 8x16 font base")
            for offset in REV1_FONT_POINTER_8X16
        ),
        *(
            _write_u32_patch(offset, 0x08000000 | NEW_FONT_BANK_8X8, "Rev 1 8x8 font base")
            for offset in REV1_FONT_POINTER_8X8
        ),
        MemoryPatch(REV1_LOOKUP_8X16, _veneer(0x08000000 | NEW_LOOKUP_8X16 | 1), "Rev 1 8x16 lookup veneer"),
        MemoryPatch(REV1_LOOKUP_8X8, _veneer(0x08000000 | NEW_LOOKUP_8X8 | 1), "Rev 1 8x8 lookup veneer"),
        MemoryPatch(
            NEW_LOOKUP_8X16,
            hook_8x16,
            "Rev 1 8x16 lookup implementation",
        ),
        MemoryPatch(
            NEW_MAPPING_TABLE_8X16,
            rom_data[
                REV1_MAPPING_TABLE_8X16_SOURCE :
                REV1_MAPPING_TABLE_8X16_SOURCE + REV1_MAPPING_TABLE_8X16_SIZE
            ],
            "Rev 1 8x16 mapping table",
        ),
        MemoryPatch(
            NEW_FONT_BANK_8X16,
            rom_data[
                REV1_FONT_BANK_8X16_SOURCE :
                REV1_FONT_BANK_8X16_SOURCE + REV1_FONT_BANK_8X16_SIZE
            ],
            "Rev 1 8x16 original font bank",
        ),
        MemoryPatch(
            NEW_LOOKUP_8X8,
            hook_8x8,
            "Rev 1 8x8 lookup implementation",
        ),
        MemoryPatch(
            NEW_MAPPING_TABLE_8X8,
            rom_data[
                REV1_MAPPING_TABLE_8X8_SOURCE :
                REV1_MAPPING_TABLE_8X8_SOURCE + REV1_MAPPING_TABLE_8X8_SIZE
            ],
            "Rev 1 8x8 mapping table",
        ),
        MemoryPatch(
            NEW_FONT_BANK_8X8,
            rom_data[
                REV1_FONT_BANK_8X8_SOURCE :
                REV1_FONT_BANK_8X8_SOURCE + REV1_FONT_BANK_8X8_SIZE
            ],
            "Rev 1 8x8 original font bank",
        ),
    ]


def apply_memory_patches(rom_data: bytearray, patches: Iterable[MemoryPatch]) -> None:
    for patch in patches:
        if patch.offset < 0 or patch.end > len(rom_data):
            raise ValueError(f"{patch.label} is outside the ROM")
        rom_data[patch.offset : patch.end] = patch.data


def map_rev1_text_offset(original_offset: int) -> int:
    if original_offset < 0x6DA84 or original_offset > 0xD025A:
        raise ValueError(f"Text offset outside the known bank: 0x{original_offset:X}")
    if original_offset < 0x70FC4:
        return original_offset + 0x94
    if original_offset == 0x70FC4:
        # Rev 1 removed the opening phrase and moved the shortened line to its own slot.
        return 0x71068
    if original_offset == 0x97AAA:
        # The preceding control block grew by two bytes in Rev 1.
        return 0x97B40
    return original_offset + 0x98


def prepare_translations(profile_id: str, entries: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return a copy of translations with profile-specific offsets/originals."""
    prepared: list[dict[str, Any]] = []
    for entry in entries:
        item = dict(entry)
        if profile_id == REV1:
            source_offset = parse_offset(item["offset"])
            item["offset"] = f"0x{map_rev1_text_offset(source_offset):X}"
            if source_offset in REV1_CHANGED_ORIGINALS:
                original = REV1_CHANGED_ORIGINALS[source_offset]
                raw = original.encode("shift_jis")
                item["original"] = original
                item["hex"] = raw.hex().upper()
                item["length"] = len(raw)
        elif profile_id != REV0:
            raise ValueError(f"Unknown profile: {profile_id}")
        prepared.append(item)
    return prepared


def validate_text_bank(
    rom_data: bytes,
    entries: Sequence[dict[str, Any]],
) -> list[tuple[int, int, int]]:
    """Validate active source bytes and return (source, target, byte_length)."""
    active: list[tuple[int, int, int, int]] = []
    for entry in entries:
        if entry.get("skiped") or not entry.get("translation"):
            continue
        source = parse_offset(entry["offset"])
        raw = bytes.fromhex(entry["hex"])
        if not raw:
            continue
        if rom_data[source : source + len(raw)] != raw:
            raise ValueError(
                f"Source text mismatch at 0x{source:X} "
                f"({entry.get('original', '')!r})"
            )
        active.append((source, source, len(raw), entry.get("length", len(raw))))

    active.sort(key=lambda item: item[1])
    for previous, current in zip(active, active[1:]):
        prev_source, prev_target, prev_len, _ = previous
        curr_source, curr_target, _, _ = current
        if prev_target + prev_len > curr_target:
            raise ValueError(
                "Text entries overlap after mapping: "
                f"0x{prev_source:X} (0x{prev_target:X}+{prev_len}) and 0x{curr_source:X}"
            )
    return [(source, target, length) for source, target, length, _ in active]
