from __future__ import annotations

import hashlib
import os
import struct
from pathlib import Path

import pytest

import patch as rom_patch
from rom_profiles import (
    NEW_LOOKUP_8X16,
    NEW_LOOKUP_8X8,
    NEW_MAPPING_TABLE_8X16,
    NEW_MAPPING_TABLE_8X8,
    PROFILES,
    REV0_HOOK_VALUE_POINTER_8X16,
    REV0_HOOK_VALUE_POINTER_8X8,
    REV1,
    build_memory_patches,
    detect_profile,
    load_json_prepatch,
    parse_offset,
    prepare_translations,
    profile_capacity,
    validate_text_bank,
)


WORKSPACE = Path(__file__).resolve().parents[2]
REPO = Path(__file__).resolve().parents[1]
ORIGINAL_NAME = "Naruto RPG - Uketsugareshi Hi no Ishi (Japan) (Rev 1).gba"
CHINESE_NAME = "Naruto RPG - Uketsugareshi Hi no Ishi (Japan) (Rev 1) (CHS).gba"


def _rom_path(env_name: str, filename: str) -> Path | None:
    configured = os.environ.get(env_name)
    if configured:
        path = Path(configured)
        return path if path.is_file() else None
    path = WORKSPACE / filename
    return path if path.is_file() else None


ORIGINAL_PATH = _rom_path("NARUTO_REV1_ROM", ORIGINAL_NAME)
if ORIGINAL_PATH is None:
    pytest.skip(
        "Rev 1 original ROM not found; set NARUTO_REV1_ROM to run integration checks",
        allow_module_level=True,
    )


@pytest.fixture(scope="module")
def original_rom() -> bytes:
    data = ORIGINAL_PATH.read_bytes()
    assert hashlib.sha256(data).hexdigest() == PROFILES[REV1].sha256
    return data


def test_rev1_translation_bank_matches_original(
    original_rom: bytes,
) -> None:
    data = rom_patch.load_translations(REPO / "translate" / "translations.json")
    prepared = prepare_translations(REV1, data)
    rom_patch.validate_translations(prepared)
    active = validate_text_bank(original_rom, prepared)
    chars = rom_patch.take_chars(prepared)

    assert detect_profile(original_rom) == REV1
    assert len(active) > 12_000
    assert len(chars) <= profile_capacity(PROFILES[REV1])


def test_prebuilt_chs_rom_has_only_expected_changes_and_valid_tables() -> None:
    chinese_path = _rom_path("NARUTO_CHS_ROM", CHINESE_NAME)
    if chinese_path is None:
        pytest.skip("set NARUTO_CHS_ROM to validate a built Rev 1 Chinese ROM")

    original = ORIGINAL_PATH.read_bytes()
    chinese = chinese_path.read_bytes()
    assert len(original) == len(chinese) == 8 * 1024 * 1024

    profile = PROFILES[REV1]
    data = rom_patch.load_translations(REPO / "translate" / "translations.json")
    prepared = prepare_translations(REV1, data)
    rom_patch.validate_translations(prepared)
    validate_text_bank(original, prepared)
    chars = rom_patch.take_chars(prepared)
    mapping = {
        char: {"mapping_key": profile.mapping_key_start_8x16 + index}
        for index, char in enumerate(chars)
    }

    for entry in prepared:
        if entry.get("skiped") or not entry.get("translation"):
            continue
        aligned = rom_patch.translation_to_fixed_length(entry["translation"], entry["original"])
        expected = rom_patch.encode_translation_for_rom(aligned, mapping)
        offset = parse_offset(entry["offset"])
        assert chinese[offset : offset + len(expected)] == expected, entry["offset"]

    def read_keys(base: int, count: int) -> list[int]:
        return [
            struct.unpack_from("<HH", chinese, base + index * 4)[0]
            for index in range(count)
        ]

    expected_new_keys = [
        profile.mapping_key_start_8x16 + index for index in range(len(chars))
    ]
    for base, count, append in (
        (NEW_MAPPING_TABLE_8X16, profile.mapping_count_8x16, profile.mapping_append_8x16),
        (NEW_MAPPING_TABLE_8X8, profile.mapping_count_8x8, profile.mapping_append_8x8),
    ):
        original_keys = read_keys(base, count)
        assert all(a <= b for a, b in zip(original_keys, original_keys[1:]))
        assert original_keys[-1] < expected_new_keys[0]
        assert read_keys(append, len(chars)) == expected_new_keys

    hook_expectations = (
        (
            NEW_LOOKUP_8X16,
            REV0_HOOK_VALUE_POINTER_8X16,
            0x08000000 | (NEW_MAPPING_TABLE_8X16 + 2),
        ),
        (
            NEW_LOOKUP_8X8,
            REV0_HOOK_VALUE_POINTER_8X8,
            0x08000000 | (NEW_MAPPING_TABLE_8X8 + 2),
        ),
    )
    for offset, stale_pointer, new_pointer in hook_expectations:
        hook = chinese[offset : offset + 0x100]
        assert struct.pack("<I", stale_pointer) not in hook
        assert hook.count(struct.pack("<I", new_pointer)) == 2

    for entry_offset, glyph_size in (
        (profile.font_entry_8x16, 0x40),
        (profile.font_entry_8x8, 0x20),
    ):
        for index in range(len(chars)):
            start = entry_offset + index * glyph_size
            assert any(chinese[start : start + glyph_size]), (entry_offset, index)

    allowed: list[tuple[int, int]] = []
    upstream = load_json_prepatch(REPO / "python" / "prepatch.json")
    for memory_patch in build_memory_patches(REV1, original, upstream):
        allowed.append((memory_patch.offset, memory_patch.end))
    allowed.extend(
        [
            (profile.count_entry_8x16, profile.count_entry_8x16 + 4),
            (profile.count_entry_8x8, profile.count_entry_8x8 + 4),
            (profile.mapping_append_8x16, profile.mapping_append_8x16 + len(chars) * 4),
            (profile.mapping_append_8x8, profile.mapping_append_8x8 + len(chars) * 4),
            (profile.font_entry_8x16, profile.font_entry_8x16 + len(chars) * 0x40),
            (profile.font_entry_8x8, profile.font_entry_8x8 + len(chars) * 0x20),
        ]
    )
    for entry in prepared:
        if entry.get("skiped") or not entry.get("translation"):
            continue
        offset = parse_offset(entry["offset"])
        aligned = rom_patch.translation_to_fixed_length(entry["translation"], entry["original"])
        encoded = rom_patch.encode_translation_for_rom(aligned, mapping)
        allowed.append((offset, offset + len(encoded)))

    coverage = [0] * (len(original) + 1)
    for start, end in allowed:
        coverage[start] += 1
        coverage[end] -= 1
    active = 0
    outside: list[int] = []
    for index, (before, after) in enumerate(zip(original, chinese)):
        active += coverage[index]
        if before != after and active <= 0:
            outside.append(index)
    assert outside == []
