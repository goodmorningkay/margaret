from __future__ import annotations

from pathlib import Path

import discord

from bot import MargaretBot
from cogs.cigarettes import SmokeCooldownTracker
from config import PROJECT_ROOT, Settings
from utils.formatting import (
    format_bytes,
    format_duration,
    format_ordinal,
    format_packs_equivalent,
)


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

    assert format_ordinal(1) == "1st"
    assert format_ordinal(2) == "2nd"
    assert format_ordinal(3) == "3rd"
    assert format_ordinal(4) == "4th"
    assert format_ordinal(10) == "10th"
    assert format_ordinal(11) == "11th"
    assert format_ordinal(12) == "12th"
    assert format_ordinal(13) == "13th"
    assert format_ordinal(21) == "21st"
    assert format_ordinal(22) == "22nd"
    assert format_ordinal(23) == "23rd"
    assert format_ordinal(100) == "100th"
    assert format_ordinal(101) == "101st"
    assert format_ordinal(111) == "111th"
    assert format_ordinal(112) == "112th"
    assert format_ordinal(113) == "113th"
    assert format_ordinal(1000) == "1,000th"
    assert format_ordinal(1001) == "1,001st"
    assert format_ordinal(1011) == "1,011th"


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
        global_commands = {cmd.name: cmd for cmd in bot_global.tree.get_commands()}
        assert set(global_commands) == {"cigarettes", "dev"}

        cig_payload = global_commands["cigarettes"].to_dict(bot_global.tree)
        assert cig_payload["integration_types"] == [0, 1]
        assert cig_payload["contexts"] == [0, 1, 2]

        dev_global_payload = global_commands["dev"].to_dict(bot_global.tree)
        assert dev_global_payload["integration_types"] == [0]
        assert dev_global_payload["contexts"] == [0]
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
        global_commands = {cmd.name: cmd for cmd in bot_scoped.tree.get_commands()}
        dev_guild_commands = {
            cmd.name: cmd
            for cmd in bot_scoped.tree.get_commands(
                guild=discord.Object(id=dev_guild_id)
            )
        }
        assert set(global_commands) == {"cigarettes"}
        assert set(dev_guild_commands) == {"dev"}

        cig_payload = global_commands["cigarettes"].to_dict(bot_scoped.tree)
        assert cig_payload["integration_types"] == [0, 1]
        assert cig_payload["contexts"] == [0, 1, 2]

        # Guild-scoped commands must not set integration_types/contexts or Discord rejects sync.
        dev_guild_payload = dev_guild_commands["dev"].to_dict(bot_scoped.tree)
        assert dev_guild_payload["integration_types"] is None
        assert dev_guild_payload["contexts"] is None
    finally:
        await bot_scoped.close()


async def test_misc_about_command_registration_and_contexts() -> None:
    settings = Settings(
        discord_token="test-token",
        dev_user_ids=frozenset(),
        dev_guild_id=None,
        db_path=Path(":memory:"),
        packs_path=PROJECT_ROOT / "data" / "packs.json",
        smoke_cooldown_seconds=7.5,
        sync_commands_on_startup=False,
        log_level="INFO",
    )
    bot = MargaretBot(settings)
    await bot.repo.connect()
    try:
        await bot.load_extension("cogs.misc")
        global_commands = {cmd.name: cmd for cmd in bot.tree.get_commands()}
        assert "about" in global_commands
        assert "misc" not in global_commands

        about_payload = global_commands["about"].to_dict(bot.tree)
        assert about_payload["integration_types"] == [0, 1]
        assert about_payload["contexts"] == [0, 1, 2]
    finally:
        await bot.close()
