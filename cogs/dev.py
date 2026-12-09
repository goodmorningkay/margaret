from __future__ import annotations

import asyncio
import logging
import math
import platform
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import discord
import psutil
from discord import app_commands
from discord.ext import commands

from ui.pagination import PaginatorView
from utils.formatting import (
    COLOR_DANGER,
    COLOR_DEV,
    COLOR_SUCCESS,
    discord_timestamp,
    format_bytes,
    format_duration,
)
from utils.packs import PackCatalogError

if TYPE_CHECKING:
    from bot import MargaretBot

log = logging.getLogger(__name__)

GUILDS_PER_PAGE = 10
MAX_DISCORD_UPLOAD_BYTES = 7_500_000  # Safely under Discord's 8–10MB default limit


@app_commands.default_permissions(administrator=True)
class DevCog(
    commands.GroupCog,
    group_name="dev",
    group_description="Developer-only bot overview, process metrics, and database tools.",
):
    """Private developer commands for inspecting and operating Margaret."""

    def __init__(self, bot: MargaretBot) -> None:
        super().__init__()
        self.bot = bot

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if await self.bot.is_developer(interaction.user):
            return True
        await interaction.response.send_message(
            "This command is restricted to Margaret's developer.",
            ephemeral=True,
        )
        return False

    # ------------------------------------------------------------------ #
    # /dev overview — Bot & Database Overview
    # ------------------------------------------------------------------ #

    @app_commands.command(
        name="overview",
        description="View bot reach, total user counts, database entries, and smoking aggregates.",
    )
    async def overview(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)

        db = await self.bot.repo.get_overview()
        guild_count = len(self.bot.guilds)
        member_reach = sum(g.member_count or 0 for g in self.bot.guilds)
        unique_cached_users = len(self.bot.users)

        embed = discord.Embed(
            title="🛠️ Margaret — Bot & Database Overview",
            color=COLOR_DEV,
            timestamp=datetime.now(UTC),
        )

        embed.add_field(
            name="Discord Reach",
            value=(
                f"Guilds: **{guild_count:,}**\n"
                f"Server Members (sum): **{member_reach:,}**\n"
                f"Cached Users: **{unique_cached_users:,}**\n"
                f"Loaded Packs: **{len(self.bot.packs):,}**"
            ),
            inline=True,
        )

        embed.add_field(
            name="Margaret Users (DB)",
            value=(
                f"Total Users: **{db.table_counts.users:,}**\n"
                f"With Pack Chosen: **{db.users_with_pack:,}**\n"
                f"Active Smokers (>0): **{db.active_smokers:,}**\n"
                f"Active 24h / 7d: **{db.active_24h:,}** / **{db.active_7d:,}**"
            ),
            inline=True,
        )

        embed.add_field(
            name="Cigarette Totals",
            value=(
                f"Current Smoked: **{db.total_current_smoked:,}**\n"
                f"Lifetime Smoked: **{db.total_lifetime_smoked:,}**\n"
                f"Lung Resets: **{db.total_resets:,}**\n"
                f"Tracked Commands: **{db.total_command_runs:,}**"
            ),
            inline=True,
        )

        embed.add_field(
            name="Database Storage & Row Counts",
            value=(
                f"File Size: **{format_bytes(db.total_file_bytes)}** "
                f"(DB: {format_bytes(db.main_file_bytes)}, WAL: {format_bytes(db.wal_file_bytes)})\n"
                f"Journal Mode: `{db.journal_mode}`\n"
                f"`users`: **{db.table_counts.users:,}** · "
                f"`pack_usage`: **{db.table_counts.pack_usage:,}**\n"
                f"`user_guilds`: **{db.table_counts.user_guilds:,}** · "
                f"`command_stats`: **{db.table_counts.command_stats:,}**\n"
                f"Total DB Rows: **{db.table_counts.total_rows:,}**"
            ),
            inline=False,
        )

        if db.top_packs:
            pack_lines = [
                f"`{idx}.` **{self.bot.packs.display_name(p.pack_id)}** — "
                f"{p.total_smoked:,} smoked ({p.unique_smokers:,} users)"
                for idx, p in enumerate(db.top_packs[:3], start=1)
            ]
            embed.add_field(
                name="Top Packs",
                value="\n".join(pack_lines),
                inline=True,
            )

        if db.top_commands:
            cmd_lines = [
                f"`/{c.command_name}` — **{c.usage_count:,}**"
                for c in db.top_commands[:5]
            ]
            embed.add_field(
                name="Top Commands",
                value="\n".join(cmd_lines),
                inline=True,
            )

        scope_note = (
            f"Dev guild: {self.bot.settings.dev_guild_id}"
            if self.bot.settings.dev_guild_id
            else "Dev commands: Global"
        )
        embed.set_footer(text=f"DB: {db.db_path} • {scope_note}")
        await interaction.followup.send(embed=embed, ephemeral=True)

    # ------------------------------------------------------------------ #
    # /dev process — Process & System Overview
    # ------------------------------------------------------------------ #

    @app_commands.command(
        name="process",
        description="View process metrics: RAM usage, CPU, ping/latency, uptime, and runtime info.",
    )
    async def process(self, interaction: discord.Interaction) -> None:
        rest_start = time.perf_counter()
        await interaction.response.defer(ephemeral=True)
        rest_ms = (time.perf_counter() - rest_start) * 1000.0

        ws_ms = self.bot.latency * 1000.0 if self.bot.latency == self.bot.latency else 0.0
        db_ms = await self.bot.repo.ping_db_ms()

        proc = self.bot.process
        mem_info = proc.memory_info()
        proc_mem_pct = proc.memory_percent()
        host_mem = psutil.virtual_memory()

        proc_cpu = proc.cpu_percent(interval=None)
        host_cpu = psutil.cpu_percent(interval=None)
        threads = proc.num_threads()
        async_tasks = len(asyncio.all_tasks())
        try:
            open_fds = str(proc.num_fds()) if hasattr(proc, "num_fds") else "N/A"
        except (psutil.Error, NotImplementedError):
            open_fds = "N/A"

        uptime_secs = (datetime.now(UTC) - self.bot.started_at).total_seconds()

        embed = discord.Embed(
            title="⚙️ Margaret — Process Overview",
            color=COLOR_DEV,
            timestamp=datetime.now(UTC),
        )

        embed.add_field(
            name="Latency / Ping",
            value=(
                f"WebSocket (Gateway): **{ws_ms:.1f} ms**\n"
                f"REST API Round-Trip: **{rest_ms:.1f} ms**\n"
                f"SQLite `SELECT 1`: **{db_ms:.2f} ms**"
            ),
            inline=True,
        )

        embed.add_field(
            name="Memory (RAM)",
            value=(
                f"Process RSS: **{format_bytes(mem_info.rss)}** ({proc_mem_pct:.2f}%)\n"
                f"Process VMS: **{format_bytes(mem_info.vms)}**\n"
                f"Host RAM: **{format_bytes(host_mem.used)}** / "
                f"{format_bytes(host_mem.total)} ({host_mem.percent:.1f}%)"
            ),
            inline=True,
        )

        embed.add_field(
            name="CPU & Async Runtime",
            value=(
                f"Process CPU: **{proc_cpu:.1f}%**\n"
                f"Host CPU: **{host_cpu:.1f}%** ({psutil.cpu_count(logical=True)} cores)\n"
                f"Threads / Tasks / FDs: **{threads}** / **{async_tasks}** / **{open_fds}**"
            ),
            inline=True,
        )

        embed.add_field(
            name="Uptime & Environment",
            value=(
                f"Uptime: **{format_duration(uptime_secs)}** "
                f"(started {discord_timestamp(self.bot.started_at, style='R')})\n"
                f"PID: `{proc.pid}` · Python `{platform.python_version()}` · "
                f"`discord.py {discord.__version__}`\n"
                f"OS: `{platform.system()} {platform.release()}` ({platform.machine()})"
                + (f" · Git `{self.bot.git_commit}`" if self.bot.git_commit else "")
            ),
            inline=False,
        )

        await interaction.followup.send(embed=embed, ephemeral=True)

    # ------------------------------------------------------------------ #
    # /dev db — Read-only Database Entries Inspector
    # ------------------------------------------------------------------ #

    @app_commands.command(
        name="db",
        description="Inspect entries in the SQLite database (read-only).",
    )
    @app_commands.describe(
        view="Which database view to inspect.",
        user="Target user (required when view is 'user').",
        limit="Number of rows to show (1–20, default 10).",
    )
    async def db_inspect(
        self,
        interaction: discord.Interaction,
        view: Literal[
            "recent_users", "top_smokers", "pack_totals", "command_stats", "user"
        ] = "recent_users",
        user: discord.User | None = None,
        limit: app_commands.Range[int, 1, 20] = 10,
    ) -> None:
        await interaction.response.defer(ephemeral=True)

        if view == "user":
            if user is None:
                await interaction.followup.send(
                    "Please provide the `user` parameter when using `view: user`.",
                    ephemeral=True,
                )
                return

            profile = await self.bot.repo.get_user(user.id)
            if profile is None:
                await interaction.followup.send(
                    f"No database entry found for **{user}** (`{user.id}`).",
                    ephemeral=True,
                )
                return

            breakdown = await self.bot.repo.get_user_pack_breakdown(user.id, limit=15)
            embed = discord.Embed(
                title=f"🗄️ DB Record — {user.display_name}",
                color=COLOR_DEV,
            )
            embed.add_field(
                name="Profile Row",
                value=(
                    f"User ID: `{profile.user_id}`\n"
                    f"Selected Pack: `{profile.selected_pack}` "
                    f"({self.bot.packs.display_name(profile.selected_pack)})\n"
                    f"Smoked (Current / Lifetime): **{profile.smoked_count:,}** / **{profile.lifetime_smoked:,}**\n"
                    f"Resets: **{profile.reset_count:,}**\n"
                    f"Last Smoked: {discord_timestamp(profile.last_smoked_at, style='f')}\n"
                    f"Created: {discord_timestamp(profile.created_at, style='f')}\n"
                    f"Updated: {discord_timestamp(profile.updated_at, style='f')}"
                ),
                inline=False,
            )
            if breakdown:
                pack_lines = [
                    f"• **{self.bot.packs.display_name(pid)}** (`{pid}`): **{cnt:,}**"
                    for pid, cnt in breakdown
                ]
                embed.add_field(
                    name="Per-Pack Breakdown (`pack_usage`)",
                    value="\n".join(pack_lines),
                    inline=False,
                )
            await interaction.followup.send(embed=embed, ephemeral=True)
            return

        if view in ("recent_users", "top_smokers"):
            rows = (
                await self.bot.repo.get_recent_users(limit=limit)
                if view == "recent_users"
                else await self.bot.repo.get_top_smokers_raw(limit=limit)
            )
            title = (
                f"🗄️ Recent Users (top {limit})"
                if view == "recent_users"
                else f"🗄️ Top Smokers Raw (top {limit})"
            )
            if not rows:
                desc = "*No rows in `users` yet.*"
            else:
                lines = [
                    f"`{idx}.` <@{r.user_id}> (`{r.user_id}`) — "
                    f"**{r.smoked_count:,}** (life: {r.lifetime_smoked:,}, resets: {r.reset_count}) · "
                    f"`{r.selected_pack or 'none'}` · {discord_timestamp(r.updated_at, style='R')}"
                    for idx, r in enumerate(rows, start=1)
                ]
                desc = "\n".join(lines)

            embed = discord.Embed(title=title, description=desc, color=COLOR_DEV)
            await interaction.followup.send(
                embed=embed,
                ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return

        if view == "pack_totals":
            totals = await self.bot.repo.get_pack_totals(limit=limit)
            desc = (
                "\n".join(
                    f"`{idx}.` **{self.bot.packs.display_name(p.pack_id)}** (`{p.pack_id}`) — "
                    f"**{p.total_smoked:,}** smoked across **{p.unique_smokers:,}** user(s)"
                    for idx, p in enumerate(totals, start=1)
                )
                if totals
                else "*No rows in `pack_usage` yet.*"
            )
            embed = discord.Embed(
                title="🗄️ Pack Usage Totals", description=desc, color=COLOR_DEV
            )
            await interaction.followup.send(embed=embed, ephemeral=True)
            return

        stats = await self.bot.repo.get_command_stats(limit=limit)
        desc = (
            "\n".join(
                f"`/{s.command_name}` — **{s.usage_count:,}** runs · "
                f"last {discord_timestamp(s.last_used_at, style='R')}"
                for s in stats
            )
            if stats
            else "*No command usage recorded yet.*"
        )
        embed = discord.Embed(
            title="🗄️ Command Usage Stats", description=desc, color=COLOR_DEV
        )
        await interaction.followup.send(embed=embed, ephemeral=True)

    # ------------------------------------------------------------------ #
    # /dev guilds — Connected Servers Overview
    # ------------------------------------------------------------------ #

    @app_commands.command(
        name="guilds",
        description="List all servers Margaret is currently in with member & smoker counts.",
    )
    async def guilds(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)

        guild_smoker_counts = await self.bot.repo.get_guild_user_counts()
        sorted_guilds = sorted(
            self.bot.guilds,
            key=lambda g: (g.member_count or 0, g.name.lower()),
            reverse=True,
        )

        if not sorted_guilds:
            await interaction.followup.send(
                "Margaret is not currently in any servers.", ephemeral=True
            )
            return

        total_pages = max(1, math.ceil(len(sorted_guilds) / GUILDS_PER_PAGE))

        async def _render_page(page_idx: int) -> discord.Embed:
            start = page_idx * GUILDS_PER_PAGE
            chunk = sorted_guilds[start : start + GUILDS_PER_PAGE]
            lines = [
                f"`{idx}.` **{g.name}** (`{g.id}`)\n"
                f"Members: **{g.member_count or 0:,}** · "
                f"Margaret users seen: **{guild_smoker_counts.get(g.id, 0):,}**"
                for idx, g in enumerate(chunk, start=start + 1)
            ]
            embed = discord.Embed(
                title=f"🌐 Connected Servers ({len(sorted_guilds):,})",
                description="\n\n".join(lines),
                color=COLOR_DEV,
            )
            embed.set_footer(text=f"Page {page_idx + 1}/{total_pages}")
            return embed

        first_embed = await _render_page(0)
        if total_pages == 1:
            await interaction.followup.send(embed=first_embed, ephemeral=True)
            return

        view = PaginatorView(
            author_id=interaction.user.id,
            total_pages=total_pages,
            render_page=_render_page,
        )
        msg = await interaction.followup.send(
            embed=first_embed, view=view, ephemeral=True, wait=True
        )
        view.message = msg

    # ------------------------------------------------------------------ #
    # /dev reload — Hot-reload packs.json and/or cogs
    # ------------------------------------------------------------------ #

    @app_commands.command(
        name="reload",
        description="Hot-reload data/packs.json (and optionally bot cogs) without restarting.",
    )
    @app_commands.describe(target="Reload only packs.json (default) or packs + all cogs.")
    async def reload(
        self,
        interaction: discord.Interaction,
        target: Literal["packs", "all"] = "packs",
    ) -> None:
        await interaction.response.defer(ephemeral=True)

        try:
            pack_count = self.bot.packs.reload()
        except PackCatalogError as exc:
            embed = discord.Embed(
                title="❌ Pack Reload Failed",
                description=(
                    f"Could not reload `{self.bot.packs.path.name}`:\n"
                    f"```{exc}```\n"
                    "The previous valid pack list is still active."
                ),
                color=COLOR_DANGER,
            )
            await interaction.followup.send(embed=embed, ephemeral=True)
            return

        if target == "packs":
            embed = discord.Embed(
                title="✅ Packs Reloaded",
                description=f"Loaded **{pack_count}** packs from `{self.bot.packs.path.name}`.",
                color=COLOR_SUCCESS,
            )
            await interaction.followup.send(embed=embed, ephemeral=True)
            return

        reloaded: list[str] = []
        failed: list[str] = []
        for ext in ("cogs.cigarettes", "cogs.dev"):
            try:
                await self.bot.reload_extension(ext)
                reloaded.append(ext)
            except Exception as exc:
                log.exception("Failed to reload extension %s", ext)
                failed.append(f"{ext}: {exc}")

        lines = [f"Packs loaded: **{pack_count}**"]
        if reloaded:
            lines.append(f"Reloaded cogs: {', '.join(f'`{e}`' for e in reloaded)}")
        if failed:
            lines.append("Failures:\n" + "\n".join(f"- `{f}`" for f in failed))

        embed = discord.Embed(
            title="🔄 Reload Complete" if not failed else "⚠️ Reload Completed With Errors",
            description="\n".join(lines),
            color=COLOR_SUCCESS if not failed else COLOR_DANGER,
        )
        await interaction.followup.send(embed=embed, ephemeral=True)

    # ------------------------------------------------------------------ #
    # /dev sync — Explicit Slash Command Sync
    # ------------------------------------------------------------------ #

    @app_commands.command(
        name="sync",
        description="Sync slash commands with Discord (auto, dev guild, or global).",
    )
    @app_commands.describe(
        scope="auto (dev guild if configured, else global), dev_guild (instant), or global."
    )
    async def sync(
        self,
        interaction: discord.Interaction,
        scope: Literal["auto", "dev_guild", "global"] = "auto",
    ) -> None:
        await interaction.response.defer(ephemeral=True)

        resolved_scope = (
            ("dev_guild" if self.bot.settings.dev_guild_id is not None else "global")
            if scope == "auto"
            else scope
        )

        if resolved_scope == "dev_guild":
            if self.bot.settings.dev_guild_id is None:
                await interaction.followup.send(
                    "`DEV_GUILD_ID` is not configured in `.env`. Use `scope: global` instead.",
                    ephemeral=True,
                )
                return
            guild_obj = discord.Object(id=self.bot.settings.dev_guild_id)
            synced = await self.bot.tree.sync(guild=guild_obj)
            names = ", ".join(f"`/{c.name}`" for c in synced) or "*(none)*"
            await interaction.followup.send(
                f"Synced **{len(synced)}** command group(s) to dev guild "
                f"`{self.bot.settings.dev_guild_id}`: {names}",
                ephemeral=True,
            )
            return

        global_synced = await self.bot.tree.sync()
        parts = [
            f"Global: **{len(global_synced)}** ({', '.join(f'`/{c.name}`' for c in global_synced) or 'none'})"
        ]
        if self.bot.settings.dev_guild_id is not None:
            dev_synced = await self.bot.tree.sync(
                guild=discord.Object(id=self.bot.settings.dev_guild_id)
            )
            parts.append(
                f"Dev guild `{self.bot.settings.dev_guild_id}`: **{len(dev_synced)}** "
                f"({', '.join(f'`/{c.name}`' for c in dev_synced) or 'none'})"
            )
        await interaction.followup.send(
            "Slash command sync complete:\n" + "\n".join(f"• {p}" for p in parts),
            ephemeral=True,
        )

    # ------------------------------------------------------------------ #
    # /dev backup — Safe Online SQLite Backup
    # ------------------------------------------------------------------ #

    @app_commands.command(
        name="backup",
        description="Create a consistent SQLite snapshot and receive it privately.",
    )
    async def backup(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)

        timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        filename = f"margaret-backup-{timestamp}.db"

        with tempfile.TemporaryDirectory(prefix="margaret_backup_") as tmp_dir:
            tmp_path = Path(tmp_dir) / filename
            await self.bot.repo.create_backup(tmp_path)
            size_bytes = tmp_path.stat().st_size

            if size_bytes <= MAX_DISCORD_UPLOAD_BYTES:
                discord_file = discord.File(tmp_path, filename=filename)
                try:
                    await interaction.followup.send(
                        content=(
                            f"Snapshot created (`{format_bytes(size_bytes)}`). "
                            "Keep this file safe — it contains Margaret's full SQLite database."
                        ),
                        file=discord_file,
                        ephemeral=True,
                    )
                finally:
                    discord_file.close()
                return

        # Fallback if DB ever grows larger than Discord's attachment limit
        disk_dir = (
            self.bot.settings.db_path.parent / "backups"
            if self.bot.repo.db_path is not None
            else Path("data/backups")
        )
        disk_path = await self.bot.repo.create_backup(disk_dir / filename)
        await interaction.followup.send(
            content=(
                f"Database snapshot is too large to upload directly "
                f"(`{format_bytes(disk_path.stat().st_size)}`).\n"
                f"Saved on disk at: `{disk_path}`"
            ),
            ephemeral=True,
        )


async def setup(bot: MargaretBot) -> None:
    cog = DevCog(bot)
    if bot.settings.dev_guild_id is not None:
        await bot.add_cog(
            cog,
            guild=discord.Object(id=bot.settings.dev_guild_id),
        )
    else:
        # Keep global /dev restricted to guild installs so it never leaks to user profiles or DMs.
        if cog.app_command is not None:
            cog.app_command.guild_only = True
            cog.app_command.allowed_installs = app_commands.AppInstallationType(
                guild=True, user=False
            )
            cog.app_command.allowed_contexts = app_commands.AppCommandContext(
                guild=True, dm_channel=False, private_channel=False
            )
        await bot.add_cog(cog)
