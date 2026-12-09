from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent


def _parse_bool(raw: str | None, *, default: bool) -> bool:
    if raw is None or not raw.strip():
        return default
    value = raw.strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"Invalid boolean value: {raw!r}")


def _parse_int_set(raw: str | None) -> frozenset[int]:
    if raw is None or not raw.strip():
        return frozenset()
    ids: set[int] = set()
    for part in raw.split(","):
        cleaned = part.strip()
        if not cleaned:
            continue
        try:
            ids.add(int(cleaned))
        except ValueError as exc:
            raise ValueError(f"Invalid Discord ID in DEV_USER_IDS: {cleaned!r}") from exc
    return frozenset(ids)


def _parse_optional_int(raw: str | None, *, env_name: str) -> int | None:
    if raw is None or not raw.strip():
        return None
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Invalid integer for {env_name}: {raw!r}") from exc


def _resolve_path(raw: str | None, *, default_relative: str) -> Path:
    value = raw.strip() if raw and raw.strip() else default_relative
    path = Path(value)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path


@dataclass(frozen=True, slots=True)
class Settings:
    """Runtime configuration for Margaret."""

    discord_token: str
    dev_user_ids: frozenset[int]
    dev_guild_id: int | None
    db_path: Path
    packs_path: Path
    smoke_cooldown_seconds: float
    sync_commands_on_startup: bool
    log_level: str


def load_settings(*, require_token: bool = True) -> Settings:
    """Load Margaret's settings from .env and environment variables."""
    load_dotenv(PROJECT_ROOT / ".env")

    token = os.getenv("DISCORD_TOKEN", "").strip()
    if require_token and not token:
        raise RuntimeError(
            "DISCORD_TOKEN is not set. Copy .env.example to .env and set DISCORD_TOKEN."
        )

    raw_cooldown = os.getenv("SMOKE_COOLDOWN_SECONDS", "7.5").strip() or "7.5"
    try:
        smoke_cooldown = float(raw_cooldown)
    except ValueError as exc:
        raise ValueError(
            f"Invalid float for SMOKE_COOLDOWN_SECONDS: {raw_cooldown!r}"
        ) from exc
    if smoke_cooldown < 0:
        raise ValueError("SMOKE_COOLDOWN_SECONDS must be >= 0.")

    log_level = (os.getenv("LOG_LEVEL", "INFO").strip() or "INFO").upper()

    return Settings(
        discord_token=token,
        dev_user_ids=_parse_int_set(os.getenv("DEV_USER_IDS")),
        dev_guild_id=_parse_optional_int(os.getenv("DEV_GUILD_ID"), env_name="DEV_GUILD_ID"),
        db_path=_resolve_path(os.getenv("DB_PATH"), default_relative="data/margaret.db"),
        packs_path=_resolve_path(os.getenv("PACKS_PATH"), default_relative="data/packs.json"),
        smoke_cooldown_seconds=smoke_cooldown,
        sync_commands_on_startup=_parse_bool(
            os.getenv("SYNC_COMMANDS_ON_STARTUP"), default=True
        ),
        log_level=log_level,
    )
