from __future__ import annotations

import logging
import subprocess
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

import discord
import psutil
from discord import app_commands
from discord.ext import commands

from config import PROJECT_ROOT, Settings, load_settings
from db.repository import Repository
from utils.packs import PackCatalog

log = logging.getLogger("margaret")


def _detect_git_commit() -> str | None:
    try:
        output = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=PROJECT_ROOT,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=2,
        )
        return output.strip() or None
    except Exception:
        return None


def configure_logging(level_name: str) -> None:
    level = getattr(logging, level_name.upper(), logging.INFO)
    log_dir = PROJECT_ROOT / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)

    file_handler = RotatingFileHandler(
        filename=log_dir / "margaret.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    root_logger.handlers.clear()
    root_logger.addHandler(console_handler)
    root_logger.addHandler(file_handler)

    # Keep discord.py's internal HTTP chatter readable at INFO level
    logging.getLogger("discord.http").setLevel(logging.WARNING)


class MargaretBot(commands.Bot):
    """Main Discord bot client for Margaret."""

    def __init__(self, settings: Settings) -> None:
        intents = discord.Intents.default()
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=intents,
            help_command=None,
        )
        self.settings = settings
        self.repo = Repository(settings.db_path)
        self.packs = PackCatalog.load_from_file(settings.packs_path)
        self.started_at: datetime = datetime.now(UTC)
        self.process = psutil.Process()
        # Prime non-blocking CPU percent baselines once on startup.
        self.process.cpu_percent(interval=None)
        psutil.cpu_percent(interval=None)
        self.git_commit: str | None = _detect_git_commit()

    async def is_developer(self, user: discord.abc.User) -> bool:
        """Check whether a user is allowed to run /dev commands."""
        if user.id in self.settings.dev_user_ids:
            return True
        return await self.is_owner(user)

    async def setup_hook(self) -> None:
        await self.repo.connect()
        log.info(
            "Connected to SQLite database at %s (%d cigarette packs loaded)",
            self.settings.db_path,
            len(self.packs),
        )

        self.tree.on_error = self._on_app_command_error

        await self.load_extension("cogs.cigarettes")
        await self.load_extension("cogs.dev")
        await self.load_extension("cogs.misc")
        log.info(
            "Loaded cogs (dev commands scope: %s)",
            f"guild {self.settings.dev_guild_id}"
            if self.settings.dev_guild_id is not None
            else "global",
        )

        if self.settings.sync_commands_on_startup:
            global_synced = await self.tree.sync()
            log.info("Synced %d global command group(s).", len(global_synced))
            if self.settings.dev_guild_id is not None:
                dev_guild = discord.Object(id=self.settings.dev_guild_id)
                dev_synced = await self.tree.sync(guild=dev_guild)
                log.info(
                    "Synced %d dev command group(s) to guild %d.",
                    len(dev_synced),
                    self.settings.dev_guild_id,
                )

    async def on_ready(self) -> None:
        assert self.user is not None
        log.info(
            "Margaret is online as %s (ID: %d) in %d guild(s).",
            self.user,
            self.user.id,
            len(self.guilds),
        )
        await self.change_presence(
            activity=discord.Activity(
                type=discord.ActivityType.watching,
                name="the ashtray | /cigarettes",
            )
        )

    async def _on_app_command_error(
        self,
        interaction: discord.Interaction,
        error: app_commands.AppCommandError,
    ) -> None:
        if isinstance(error, app_commands.CheckFailure):
            # Cog-level interaction_check already responds when rejecting non-devs.
            if not interaction.response.is_done():
                await interaction.response.send_message(
                    "You don't have permission to use this command.",
                    ephemeral=True,
                )
            return

        if isinstance(error, app_commands.CommandOnCooldown):
            msg = f"Try again in **{error.retry_after:.1f}s**."
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
            return

        log.exception(
            "Unhandled app command error in /%s (user=%d, guild=%s)",
            interaction.command.qualified_name if interaction.command else "unknown",
            interaction.user.id,
            interaction.guild_id,
            exc_info=error,
        )
        fallback = "Something went wrong. Try again."
        try:
            if interaction.response.is_done():
                await interaction.followup.send(fallback, ephemeral=True)
            else:
                await interaction.response.send_message(fallback, ephemeral=True)
        except discord.HTTPException:
            pass

    async def close(self) -> None:
        log.info("Shutting down Margaret...")
        try:
            await self.repo.close()
        finally:
            await super().close()


def main() -> None:
    settings = load_settings(require_token=True)
    configure_logging(settings.log_level)
    bot = MargaretBot(settings)
    bot.run(settings.discord_token, log_handler=None)


if __name__ == "__main__":
    main()
