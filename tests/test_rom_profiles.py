from __future__ import annotations

import hashlib
import struct
from dataclasses import replace

import pytest

from rom_profiles import (
    AUTO,
    NEW_LOOKUP_8X16,
    NEW_LOOKUP_8X8,
    NEW_MAPPING_TABLE_8X16,
    NEW_MAPPING_TABLE_8X8,
    PROFILES,
    REV0,
    REV0_HOOK_VALUE_POINTER_8X16,
    REV0_HOOK_VALUE_POINTER_8X8,
    REV1,
    REV1_CHANGED_ORIGINALS,
    REV1_FONT_POINTER_8X16,
    REV1_FONT_POINTER_8X16_VALUE,
    REV1_FONT_POINTER_8X8,
    REV1_FONT_POINTER_8X8_VALUE,
    REV1_LOOKUP_8X16,
    REV1_LOOKUP_8X8,
    REV1_LOOKUP_PREFIX,
    REV1_TITLE_DIM_TEXT_IMPROVED,
    REV1_TITLE_DIM_TEXT_ORIGINAL,
    REV1_TITLE_DIM_TEXT_PALETTE,
    MemoryPatch,
    UnsupportedRomError,
    _rewrite_hook_pointer,
    build_memory_patches,
    detect_profile,
    map_rev1_text_offset,
    parse_offset,
    prepare_translations,
    profile_capacity,
    resolve_profile,
    validate_text_bank,
)


def test_supported_profiles_and_capacity() -> None:
    assert set(PROFILES) == {REV0, REV1}
    assert PROFILES[REV0].sha256 == "df4c388a4f900b9a1eca038db591533864d9dbb98c00f41ad076b5b55c877538"
    assert PROFILES[REV1].sha256 == "8b38c03b9b4e5caafc5421429ba1072228a172fc54a4833731f3ea8d417e1e80"
    assert profile_capacity(PROFILES[REV0]) == 2157
    assert profile_capacity(PROFILES[REV1]) == 2157


def test_auto_detection_and_explicit_version(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = b"fake-rom"
    fake_hash = hashlib.sha256(fake).hexdigest()
    monkeypatch.setitem(PROFILES, REV1, replace(PROFILES[REV1], sha256=fake_hash))

    assert detect_profile(fake) == REV1
    assert resolve_profile(AUTO, fake) == REV1
    assert resolve_profile(REV1.upper(), fake) == REV1

    with pytest.raises(UnsupportedRomError, match="SHA-256 mismatch"):
        resolve_profile(REV1, b"other")
    with pytest.raises(UnsupportedRomError, match="SHA-256 mismatch"):
        resolve_profile(REV0.upper(), fake)
    with pytest.raises(UnsupportedRomError, match="Unknown profile"):
        resolve_profile("rev2", fake)
    with pytest.raises(UnsupportedRomError, match="Unsupported ROM"):
        detect_profile(b"unknown")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (0x1234, 0x1234),
        ("0x1F", 0x1F),
        (" 42 ", 42),
    ],
)
def test_parse_offset(value: str | int, expected: int) -> None:
    assert parse_offset(value) == expected


def test_rewrite_hook_pointer_requires_exactly_one_stale_literal() -> None:
    old = 0x08476412
    new = 0x084EABE2
    hook = b"\x00\x01" + struct.pack("<I", old) + b"\x02\x03"

    rewritten = _rewrite_hook_pointer(hook, old, new, "test hook")
    assert rewritten.count(struct.pack("<I", old)) == 0
    assert rewritten.count(struct.pack("<I", new)) == 1

    with pytest.raises(ValueError, match="expected one stale pointer"):
        _rewrite_hook_pointer(b"\x00" * 8, old, new, "test hook")
    with pytest.raises(ValueError, match="expected one stale pointer"):
        _rewrite_hook_pointer(hook + struct.pack("<I", old), old, new, "test hook")


def _synthetic_rev1_rom() -> bytearray:
    rom = bytearray(b"\xFF" * 0x800000)
    for offset in REV1_FONT_POINTER_8X16:
        struct.pack_into("<I", rom, offset, REV1_FONT_POINTER_8X16_VALUE)
    for offset in REV1_FONT_POINTER_8X8:
        struct.pack_into("<I", rom, offset, REV1_FONT_POINTER_8X8_VALUE)
    for offset in (REV1_LOOKUP_8X16, REV1_LOOKUP_8X8):
        rom[offset : offset + len(REV1_LOOKUP_PREFIX)] = REV1_LOOKUP_PREFIX
    struct.pack_into(
        "<H", rom, REV1_TITLE_DIM_TEXT_PALETTE, REV1_TITLE_DIM_TEXT_ORIGINAL
    )
    return rom


def _synthetic_prepatch(hook_8x16: bytes, hook_8x8: bytes) -> list[MemoryPatch]:
    return [
        MemoryPatch(NEW_LOOKUP_8X16, hook_8x16, "upstream 8x16"),
        MemoryPatch(NEW_LOOKUP_8X8, hook_8x8, "upstream 8x8"),
    ]


def test_build_rev1_memory_patches_relocates_hooks_and_tables() -> None:
    rom = _synthetic_rev1_rom()
    hook_8x16 = b"\x11" * 0x20 + struct.pack("<I", REV0_HOOK_VALUE_POINTER_8X16) + b"\x22" * 0x10
    hook_8x8 = b"\x33" * 0x20 + struct.pack("<I", REV0_HOOK_VALUE_POINTER_8X8) + b"\x44" * 0x10

    patches = build_memory_patches(REV1, bytes(rom), _synthetic_prepatch(hook_8x16, hook_8x8))
    by_offset = {patch.offset: patch for patch in patches}

    relocated_16 = by_offset[NEW_LOOKUP_8X16].data
    relocated_8 = by_offset[NEW_LOOKUP_8X8].data
    assert struct.pack("<I", REV0_HOOK_VALUE_POINTER_8X16) not in relocated_16
    assert struct.pack("<I", REV0_HOOK_VALUE_POINTER_8X8) not in relocated_8
    assert relocated_16.count(struct.pack("<I", 0x08000000 | (NEW_MAPPING_TABLE_8X16 + 2))) == 1
    assert relocated_8.count(struct.pack("<I", 0x08000000 | (NEW_MAPPING_TABLE_8X8 + 2))) == 1
    assert NEW_MAPPING_TABLE_8X16 in by_offset
    assert NEW_MAPPING_TABLE_8X8 in by_offset
    assert by_offset[REV1_TITLE_DIM_TEXT_PALETTE].data == struct.pack(
        "<H", REV1_TITLE_DIM_TEXT_IMPROVED
    )
    assert len(patches) == 13


def test_build_rev1_memory_patches_rejects_bad_sources_or_occupied_space() -> None:
    hook_8x16 = b"\x11" * 0x20 + struct.pack("<I", REV0_HOOK_VALUE_POINTER_8X16) + b"\x22" * 0x10
    hook_8x8 = b"\x33" * 0x20 + struct.pack("<I", REV0_HOOK_VALUE_POINTER_8X8) + b"\x44" * 0x10
    prepatch = _synthetic_prepatch(hook_8x16, hook_8x8)

    bad_pointer = _synthetic_rev1_rom()
    struct.pack_into("<I", bad_pointer, REV1_FONT_POINTER_8X16[0], 0)
    with pytest.raises(ValueError, match="Unexpected Rev 1 8x16 font pointer"):
        build_memory_patches(REV1, bytes(bad_pointer), prepatch)

    bad_palette = _synthetic_rev1_rom()
    struct.pack_into("<H", bad_palette, REV1_TITLE_DIM_TEXT_PALETTE, 0x7FFF)
    with pytest.raises(ValueError, match="Unexpected Rev 1 title text palette"):
        build_memory_patches(REV1, bytes(bad_palette), prepatch)

    occupied = _synthetic_rev1_rom()
    occupied[NEW_MAPPING_TABLE_8X16] = 0
    with pytest.raises(ValueError, match="not free space"):
        build_memory_patches(REV1, bytes(occupied), prepatch)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (0x6DA84, 0x6DA84 + 0x94),
        (0x70FC3, 0x70FC3 + 0x94),
        (0x70FC4, 0x71068),
        (0x97AAA, 0x97B40),
        (0x97AAB, 0x97AAB + 0x98),
        (0xD025A, 0xD025A + 0x98),
    ],
)
def test_map_rev1_text_offset(source: int, expected: int) -> None:
    assert map_rev1_text_offset(source) == expected


@pytest.mark.parametrize("source", [0x6DA83, 0xD025B])
def test_map_rev1_text_offset_rejects_outside_bank(source: int) -> None:
    with pytest.raises(ValueError, match="outside the known bank"):
        map_rev1_text_offset(source)


def test_prepare_translations_maps_offsets_and_replaces_changed_originals() -> None:
    changed_offset = 0x70FC4
    entries = [
        {"offset": "0x70FC4", "original": "old", "hex": "00", "length": 1, "translation": "新"},
        {"offset": "0x97AAA", "original": "old", "hex": "00", "length": 1, "translation": "文"},
        {"offset": "0x6DA84", "original": "old", "hex": "00", "length": 1, "translation": "字"},
    ]

    prepared = prepare_translations(REV1, entries)
    assert [entry["offset"] for entry in prepared] == ["0x71068", "0x97B40", "0x6DB18"]
    changed = prepared[0]
    changed_original = REV1_CHANGED_ORIGINALS[changed_offset]
    raw = changed_original.encode("shift_jis")
    assert changed["original"] == changed_original
    assert changed["hex"] == raw.hex().upper()
    assert changed["length"] == len(raw)
    assert entries[0]["original"] == "old"

    rev0 = prepare_translations(REV0, entries)
    assert rev0 == entries
    assert rev0[0] is not entries[0]
    with pytest.raises(ValueError, match="Unknown profile"):
        prepare_translations("rev9", entries)


def _text_entry(offset: int, raw: bytes, original: str = "あ", translation: str = "汉") -> dict:
    return {
        "offset": f"0x{offset:X}",
        "hex": raw.hex().upper(),
        "original": original,
        "translation": translation,
        "length": len(raw),
        "skiped": False,
    }


def test_validate_text_bank_checks_sources_and_overlap() -> None:
    rom = bytearray(0x100)
    rom[0x10:0x14] = b"\x82\xA0\x00\x00"
    entry = _text_entry(0x10, b"\x82\xA0\x00\x00")
    assert validate_text_bank(bytes(rom), [entry]) == [(0x10, 0x10, 4)]

    mismatch = bytearray(rom)
    mismatch[0x10] = 0
    with pytest.raises(ValueError, match="Source text mismatch"):
        validate_text_bank(bytes(mismatch), [entry])

    overlap_rom = bytearray(0x40)
    overlap_rom[0x10:0x18] = b"ABCDEFGH"
    overlap_rom[0x14:0x16] = b"EF"
    overlapping = [
        _text_entry(0x10, b"ABCDEFGH"),
        _text_entry(0x14, b"EF"),
    ]
    with pytest.raises(ValueError, match="Text entries overlap"):
        validate_text_bank(bytes(overlap_rom), overlapping)


def test_validate_text_bank_ignores_inactive_entries() -> None:
    skipped = _text_entry(0x10, b"\x00\x00")
    skipped["skiped"] = True
    empty = _text_entry(0x20, b"\x00\x00", translation="")
    assert validate_text_bank(b"\x00" * 0x40, [skipped, empty]) == []
