from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


@dataclass(frozen=True, slots=True)
class Pack:
    """Represents a selectable cigarette pack from packs.json."""

    id: str
    name: str
    origin: str
    style: str
    tagline: str

    @property
    def select_description(self) -> str:
        """Short description that respects Discord's 100-char select option limit."""
        summary = f"{self.origin} · {self.style}"
        if len(summary) <= 100:
            return summary
        return summary[:97] + "..."


class PackCatalogError(ValueError):
    """Raised when packs.json cannot be parsed or fails validation."""


class PackCatalog:
    """In-memory catalog of cigarette packs backed by a JSON file."""

    def __init__(self, path: Path, packs: tuple[Pack, ...]) -> None:
        self._path = path
        self._packs: tuple[Pack, ...] = packs
        self._by_id: dict[str, Pack] = {pack.id: pack for pack in packs}
        self._by_name_lower: dict[str, Pack] = {
            pack.name.lower(): pack for pack in packs
        }

    @property
    def path(self) -> Path:
        return self._path

    def __len__(self) -> int:
        return len(self._packs)

    @classmethod
    def load_from_file(cls, path: Path) -> PackCatalog:
        packs = cls._parse_file(path)
        return cls(path=path, packs=packs)

    @staticmethod
    def _parse_file(path: Path) -> tuple[Pack, ...]:
        if not path.exists():
            raise PackCatalogError(f"Pack catalog file not found: {path}")

        try:
            raw_text = path.read_text(encoding="utf-8")
            raw_data = json.loads(raw_text)
        except OSError as exc:
            raise PackCatalogError(f"Could not read pack catalog: {exc}") from exc
        except json.JSONDecodeError as exc:
            raise PackCatalogError(f"Invalid JSON in {path.name}: {exc}") from exc

        if not isinstance(raw_data, list) or not raw_data:
            raise PackCatalogError("packs.json must be a non-empty JSON array.")

        packs: list[Pack] = []
        seen_ids: set[str] = set()
        seen_names: set[str] = set()

        for idx, item in enumerate(raw_data):
            if not isinstance(item, dict):
                raise PackCatalogError(f"Entry #{idx + 1} must be a JSON object.")

            required_fields = ("id", "name", "origin", "style", "tagline")
            values: dict[str, str] = {}
            for field in required_fields:
                raw_val = item.get(field)
                if not isinstance(raw_val, str) or not raw_val.strip():
                    raise PackCatalogError(
                        f"Entry #{idx + 1} is missing non-empty string field {field!r}."
                    )
                values[field] = raw_val.strip()

            pack_id = values["id"]
            if not _SLUG_RE.match(pack_id):
                raise PackCatalogError(
                    f"Entry #{idx + 1} has invalid id {pack_id!r}. "
                    "Use lowercase letters, digits, underscores, or hyphens."
                )
            if pack_id in seen_ids:
                raise PackCatalogError(f"Duplicate pack id: {pack_id!r}")

            name = values["name"]
            if len(name) > 100:
                raise PackCatalogError(
                    f"Pack name {name!r} exceeds Discord's 100-character limit."
                )
            name_key = name.lower()
            if name_key in seen_names:
                raise PackCatalogError(f"Duplicate pack name: {name!r}")

            seen_ids.add(pack_id)
            seen_names.add(name_key)
            packs.append(
                Pack(
                    id=pack_id,
                    name=name,
                    origin=values["origin"],
                    style=values["style"],
                    tagline=values["tagline"],
                )
            )

        return tuple(packs)

    def reload(self) -> int:
        """Reload packs from disk atomically; keeps old data if validation fails."""
        new_packs = self._parse_file(self._path)
        self._packs = new_packs
        self._by_id = {pack.id: pack for pack in new_packs}
        self._by_name_lower = {pack.name.lower(): pack for pack in new_packs}
        return len(self._packs)

    def all_packs(self) -> tuple[Pack, ...]:
        return self._packs

    def get(self, pack_id: str | None) -> Pack | None:
        if not pack_id:
            return None
        return self._by_id.get(pack_id)

    def resolve(self, query: str) -> Pack | None:
        """Match a pack by exact ID or case-insensitive exact name."""
        cleaned = query.strip()
        if not cleaned:
            return None
        by_id = self._by_id.get(cleaned.lower())
        if by_id is not None:
            return by_id
        return self._by_name_lower.get(cleaned.lower())

    def search(self, query: str, *, limit: int = 25) -> list[Pack]:
        """Filter packs for Discord slash command autocomplete."""
        needle = query.strip().lower()
        if not needle:
            return list(self._packs[:limit])

        starts_with: list[Pack] = []
        contains: list[Pack] = []
        for pack in self._packs:
            haystack_name = pack.name.lower()
            haystack_meta = f"{pack.id} {pack.origin} {pack.style}".lower()
            if haystack_name.startswith(needle) or pack.id.startswith(needle):
                starts_with.append(pack)
            elif needle in haystack_name or needle in haystack_meta:
                contains.append(pack)

        return (starts_with + contains)[:limit]

    def display_name(self, pack_id: str | None) -> str:
        """Human-friendly pack label even if a pack was later retired from packs.json."""
        if not pack_id:
            return "None selected"
        pack = self._by_id.get(pack_id)
        if pack is not None:
            return pack.name
        return f"{pack_id.replace('_', ' ').title()} (retired)"
