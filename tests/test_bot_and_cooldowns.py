from __future__ import annotations

from pathlib import Path

import discord

from bot import MargaretBot
from cogs.cigarettes import SmokeCooldownTracker
from config import PROJECT_ROOT, Settings
from utils.formatting import format_bytes, format_duration, format_packs_equivalent, milestone_note


def test_smoke_cooldown_tracker_7_5_seconds() -> None:
    tracker = SmokeCooldownTracker(7.5)

    assert tracker.remaining(42, now=100.0) == 0.0
    tracker.mark_used(42, now=100.0)

    assert tracker.remaining(42, now=102.5) == 5.0
    assert tracker.remaining(42, now=107.4) > 0.0
    assert tracker.remaining(42, now=107.5) == 0.0

    # Other users are unaffected
    assert tracker.remaining(99, now=101.0) == 0.0

    # Reset clears cooldown
    tracker.mark_used(42, now=200.0)
    tracker.reset(42)
    assert tracker.remaining(42, now=200.5) == 0.0


def test_formatting_helpers() -> None:
    assert format_packs_equivalent(0) == "0 packs"
    assert format_packs_equivalent(20) == "1 pack"
    assert format_packs_equivalent(40) == "2 packs"
    assert format_packs_equivalent(25) == "1.25 packs"

    assert format_duration(45) == "45s"
    assert format_duration(3665) == "1h 1m 5s"
    assert format_duration(90061) == "1d 1h 1m 1s"

    assert format_bytes(512) == "512 B"
    assert format_bytes(2048) == "2.00 KB"

    assert milestone_note(1) is not None
    assert milestone_note(20) is not None
    assert milestone_note(200) is not None
    assert milestone_note(7) is None


async def test_dev_commands_scope_with_and_without_dev_guild() -> None:
    # Case 1: DEV_GUILD_ID omitted -> /dev registered globally
    settings_global = Settings(
        discord_token="test-token",
        dev_user_ids=frozenset({12345}),
        dev_guild_id=None,
        db_path=Path(":memory:"),
        packs_path=PROJECT_ROOT / "data" / "packs.json",
        smoke_cooldown_seconds=7.5,
        sync_commands_on_startup=False,
        log_level="INFO",
    )
    bot_global = MargaretBot(settings_global)
    await bot_global.repo.connect()
    try:
        await bot_global.load_extension("cogs.cigarettes")
        await bot_global.load_extension("cogs.dev")
        global_names = {cmd.name for cmd in bot_global.tree.get_commands()}
        assert global_names == {"cigarettes", "dev"}
    finally:
        await bot_global.close()

    # Case 2: DEV_GUILD_ID present -> /dev registered ONLY in dev guild
    dev_guild_id = 777888999
    settings_scoped = Settings(
        discord_token="test-token",
        dev_user_ids=frozenset({12345}),
        dev_guild_id=dev_guild_id,
        db_path=Path(":memory:"),
        packs_path=PROJECT_ROOT / "data" / "packs.json",
        smoke_cooldown_seconds=7.5,
        sync_commands_on_startup=False,
        log_level="INFO",
    )
    bot_scoped = MargaretBot(settings_scoped)
    await bot_scoped.repo.connect()
    try:
        await bot_scoped.load_extension("cogs.cigarettes")
        await bot_scoped.load_extension("cogs.dev")
        global_names = {cmd.name for cmd in bot_scoped.tree.get_commands()}
        dev_guild_names = {
            cmd.name
            for cmd in bot_scoped.tree.get_commands(
                guild=discord.Object(id=dev_guild_id)
            )
        }
        assert global_names == {"cigarettes"}
        assert dev_guild_names == {"dev"}
    finally:
        await bot_scoped.close()
