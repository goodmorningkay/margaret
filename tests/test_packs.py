from __future__ import annotations

import json
from pathlib import Path

import pytest

from config import PROJECT_ROOT
from utils.packs import PackCatalog, PackCatalogError


def test_default_packs_catalog_loads_all_12_curated_packs() -> None:
    catalog = PackCatalog.load_from_file(PROJECT_ROOT / "data" / "packs.json")
    names = {pack.name for pack in catalog.all_packs()}

    expected_names = {
        "Chunghwa",
        "Marlboro Gold",
        "Marlboro Red",
        "Newport Menthol",
        "Camel Unfiltered",
        "Mayfair Blue",
        "Seven Stars",
        "Lucky Strike Original Red",
        "American Spirit Blue",
        "Parliament Lights",
        "Peace",
        "Benson & Hedges Gold",
    }
    assert names == expected_names
    assert len(catalog) == 12


def test_pack_resolve_and_search() -> None:
    catalog = PackCatalog.load_from_file(PROJECT_ROOT / "data" / "packs.json")

    assert catalog.resolve("marlboro_red") is not None
    assert catalog.resolve("MARLBORO RED") is not None
    assert catalog.resolve("Benson & Hedges Gold") is not None
    assert catalog.resolve("nonexistent_brand") is None

    marlboro_matches = catalog.search("marl")
    assert {p.id for p in marlboro_matches} == {"marlboro_gold", "marlboro_red"}

    japan_matches = catalog.search("japan")
    assert {p.id for p in japan_matches} == {"seven_stars", "peace"}


def test_pack_display_name_handles_retired_and_none() -> None:
    catalog = PackCatalog.load_from_file(PROJECT_ROOT / "data" / "packs.json")

    assert catalog.display_name(None) == "None selected"
    assert catalog.display_name("chunghwa") == "Chunghwa"
    assert catalog.display_name("old_brand") == "Old Brand (retired)"


def test_reload_keeps_previous_catalog_on_invalid_json(tmp_path: Path) -> None:
    packs_file = tmp_path / "packs.json"
    packs_file.write_text(
        json.dumps(
            [
                {
                    "id": "test_pack",
                    "name": "Test Pack",
                    "origin": "🇺🇸 USA",
                    "style": "Full Flavor",
                    "tagline": "Smooth test draw.",
                }
            ]
        ),
        encoding="utf-8",
    )

    catalog = PackCatalog.load_from_file(packs_file)
    assert len(catalog) == 1

    # Corrupt file and verify reload fails safely without wiping loaded data.
    packs_file.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(PackCatalogError):
        catalog.reload()

    assert len(catalog) == 1
    assert catalog.get("test_pack") is not None


def test_duplicate_ids_raise_catalog_error(tmp_path: Path) -> None:
    packs_file = tmp_path / "packs.json"
    packs_file.write_text(
        json.dumps(
            [
                {
                    "id": "dup_pack",
                    "name": "Pack One",
                    "origin": "🇺🇸 USA",
                    "style": "Full",
                    "tagline": "First.",
                },
                {
                    "id": "dup_pack",
                    "name": "Pack Two",
                    "origin": "🇬🇧 UK",
                    "style": "Light",
                    "tagline": "Second.",
                },
            ]
        ),
        encoding="utf-8",
    )

    with pytest.raises(PackCatalogError, match="Duplicate pack id"):
        PackCatalog.load_from_file(packs_file)
