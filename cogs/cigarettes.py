from __future__ import annotations

import logging
import math
import time
from typing import TYPE_CHECKING, Literal

import discord
from discord import app_commands
from discord.ext import commands

from ui.confirm_reset import ConfirmResetView
from ui.pack_select import PackSelectView, SmokeNowView
from ui.pagination import PaginatorView
from utils.formatting import (
    COLOR_DANGER,
    COLOR_EMBER,
    COLOR_SMOKE,
    COLOR_SUCCESS,
    discord_timestamp,
    format_packs_equivalent,
    milestone_note,
    pick_smoke_line,
    rank_badge,
)
from utils.packs import Pack

if TYPE_CHECKING:
    from bot import MargaretBot

log = logging.getLogger(__name__)

PACKS_PER_PAGE = 8
LEADERBOARD_PER_PAGE = 10


class SmokeCooldownTracker:
    """In-memory per-user cooldown tracker supporting fractional seconds."""

    def __init__(self, cooldown_seconds: float) -> None:
        self._cooldown_seconds = max(0.0, cooldown_seconds)
        self._last_used: dict[int, float] = {}

    @property
    def cooldown_seconds(self) -> float:
        return self._cooldown_seconds

    def remaining(self, user_id: int, *, now: float | None = None) -> float:
        if self._cooldown_seconds <= 0:
            return 0.0
        last = self._last_used.get(user_id)
        if last is None:
            return 0.0
        current = time.monotonic() if now is None else now
        elapsed = current - last
        left = self._cooldown_seconds - elapsed
        if left <= 0:
            self._last_used.pop(user_id, None)
            return 0.0
        return left

    def mark_used(self, user_id: int, *, now: float | None = None) -> None:
        if self._cooldown_seconds <= 0:
            return
        current = time.monotonic() if now is None else now
        self._last_used[user_id] = current
        # Opportunistically prune expired entries if the map gets large.
        if len(self._last_used) > 1000:
            cutoff = current - self._cooldown_seconds
            expired = [uid for uid, ts in self._last_used.items() if ts <= cutoff]
            for uid in expired:
                self._last_used.pop(uid, None)

    def reset(self, user_id: int) -> None:
        self._last_used.pop(user_id, None)


@app_commands.allowed_installs(guilds=True, users=True)
@app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
class CigarettesCog(
    commands.GroupCog,
    group_name="cigarettes",
    group_description="Smoke cigarettes, pick your pack, and view the leaderboard.",
):
    """Core cigarette smoking commands for Margaret."""

    def __init__(self, bot: MargaretBot) -> None:
        super().__init__()
        self.bot = bot
        self.cooldowns = SmokeCooldownTracker(bot.settings.smoke_cooldown_seconds)

    async def _track(self, command_name: str, interaction: discord.Interaction) -> None:
        try:
            await self.bot.repo.record_command_usage(command_name)
            if interaction.guild_id is not None:
                await self.bot.repo.record_user_guild(
                    interaction.guild_id, interaction.user.id
                )
        except Exception:
            log.exception("Failed to record telemetry for %s", command_name)

    def _build_smoke_embed(
        self,
        user: discord.abc.User,
        pack: Pack,
        smoked_count: int,
    ) -> discord.Embed:
        lines = [pick_smoke_line(pack)]
        milestone = milestone_note(smoked_count)
        if milestone:
            lines.append(f"\n✨ *{milestone}*")

        embed = discord.Embed(
            description="\n".join(lines),
            color=COLOR_EMBER,
        )
        embed.set_author(
            name=f"🚬 {user.display_name} lit up a {pack.name}",
            icon_url=user.display_avatar.url,
        )
        embed.add_field(
            name="Cigarettes Smoked",
            value=f"**{smoked_count:,}** ({format_packs_equivalent(smoked_count)})",
            inline=True,
        )
        embed.add_field(
            name="Pack",
            value=f"{pack.name}\n{pack.origin} · {pack.style}",
            inline=True,
        )
        return embed

    async def _execute_smoke(
        self,
        interaction: discord.Interaction,
        pack: Pack,
        *,
        ephemeral_on_cooldown: bool = True,
    ) -> bool:
        """Apply cooldown, record a smoked cigarette, and send the public embed."""
        user_id = interaction.user.id
        remaining = self.cooldowns.remaining(user_id)
        if remaining > 0:
            msg = f"Slow down — wait **{remaining:.1f}s** before lighting another cigarette."
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=ephemeral_on_cooldown)
            else:
                await interaction.response.send_message(
                    msg, ephemeral=ephemeral_on_cooldown
                )
            return False

        self.cooldowns.mark_used(user_id)
        try:
            result = await self.bot.repo.record_smoke(
                user_id,
                pack.id,
                guild_id=interaction.guild_id,
            )
        except Exception:
            self.cooldowns.reset(user_id)
            raise

        embed = self._build_smoke_embed(interaction.user, pack, result.smoked_count)
        if interaction.response.is_done():
            await interaction.followup.send(embed=embed, ephemeral=False)
        else:
            await interaction.response.send_message(embed=embed)
        return True

    def _build_pack_chosen_embed(
        self, pack: Pack, *, smoked_count: int, prompt_smoke: bool = False
    ) -> discord.Embed:
        desc = (
            f"You picked **{pack.name}** ({pack.origin} · {pack.style}).\n"
            f"*{pack.tagline}*"
        )
        if prompt_smoke:
            desc += "\n\nClick the button below or run `/cigarettes smoke` to light one up."
        else:
            desc += "\n\nRun `/cigarettes smoke` whenever you're ready to light up."

        embed = discord.Embed(
            title="🚬 Pack Selected",
            description=desc,
            color=COLOR_SUCCESS,
        )
        if smoked_count > 0:
            embed.set_footer(
                text=f"Your smoked count ({smoked_count:,}) was kept intact."
            )
        return embed

    # ------------------------------------------------------------------ #
    # /cigarettes smoke
    # ------------------------------------------------------------------ #

    @app_commands.command(
        name="smoke",
        description="Smoke a cigarette from your chosen pack.",
    )
    async def smoke(self, interaction: discord.Interaction) -> None:
        await self._track("cigarettes smoke", interaction)
        profile = await self.bot.repo.get_user(interaction.user.id)
        selected_pack = self.bot.packs.get(profile.selected_pack) if profile else None

        if selected_pack is None:
            is_retired = bool(profile and profile.selected_pack)
            title = (
                "Your Previous Pack Was Retired"
                if is_retired
                else "Choose a Pack First"
            )
            description = (
                f"Your previous pack (`{profile.selected_pack}`) is no longer on the menu. "
                "Pick a new pack below to keep smoking — your count is safe!"
                if is_retired and profile is not None
                else "You haven't picked a cigarette pack yet! Choose one from the menu below (or use `/cigarettes pick`)."
            )
            embed = discord.Embed(
                title=f"🚬 {title}",
                description=description,
                color=COLOR_SMOKE,
            )

            async def _on_pack_selected(
                select_interaction: discord.Interaction, pack: Pack
            ) -> None:
                updated = await self.bot.repo.set_selected_pack(
                    select_interaction.user.id,
                    pack.id,
                    guild_id=select_interaction.guild_id,
                )

                async def _on_smoke_now(btn_interaction: discord.Interaction) -> None:
                    await self._track("cigarettes smoke", btn_interaction)
                    await self._execute_smoke(btn_interaction, pack)

                smoke_now_view = SmokeNowView(
                    author_id=select_interaction.user.id,
                    pack_name=pack.name,
                    on_smoke=_on_smoke_now,
                )
                chosen_embed = self._build_pack_chosen_embed(
                    pack, smoked_count=updated.smoked_count, prompt_smoke=True
                )
                await select_interaction.response.edit_message(
                    embed=chosen_embed,
                    view=smoke_now_view,
                )
                smoke_now_view.message = await select_interaction.original_response()

            picker_view = PackSelectView(
                author_id=interaction.user.id,
                packs=self.bot.packs.all_packs(),
                current_pack_id=None,
                on_select=_on_pack_selected,
                placeholder="Pick your cigarette pack...",
            )
            await interaction.response.send_message(
                embed=embed, view=picker_view, ephemeral=True
            )
            picker_view.message = await interaction.original_response()
            return

        await self._execute_smoke(interaction, selected_pack)

    # ------------------------------------------------------------------ #
    # /cigarettes pick
    # ------------------------------------------------------------------ #

    async def pack_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        matches = self.bot.packs.search(current, limit=25)
        return [
            app_commands.Choice(
                name=f"{pack.name} ({pack.style})"[:100],
                value=pack.id,
            )
            for pack in matches
        ]

    @app_commands.command(
        name="pick",
        description="Choose which pack of cigarettes you want to smoke.",
    )
    @app_commands.describe(pack="Optional pack name to select immediately (leave blank for a menu).")
    @app_commands.autocomplete(pack=pack_autocomplete)
    async def pick(
        self, interaction: discord.Interaction, pack: str | None = None
    ) -> None:
        await self._track("cigarettes pick", interaction)
        profile = await self.bot.repo.get_user(interaction.user.id)
        current_pack_id = profile.selected_pack if profile else None

        if pack is not None:
            resolved = self.bot.packs.resolve(pack)
            if resolved is None:
                await interaction.response.send_message(
                    f"I couldn't find a pack matching **{pack}**. "
                    "Use `/cigarettes packs` to browse available packs or pick from autocomplete.",
                    ephemeral=True,
                )
                return

            updated = await self.bot.repo.set_selected_pack(
                interaction.user.id,
                resolved.id,
                guild_id=interaction.guild_id,
            )
            embed = self._build_pack_chosen_embed(
                resolved, smoked_count=updated.smoked_count
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return

        current_label = self.bot.packs.display_name(current_pack_id)
        embed = discord.Embed(
            title="🚬 Pick Your Pack",
            description=(
                f"Currently selected: **{current_label}**\n"
                "Choose a pack from the dropdown below."
            ),
            color=COLOR_EMBER,
        )

        async def _on_selected(
            select_interaction: discord.Interaction, chosen: Pack
        ) -> None:
            updated = await self.bot.repo.set_selected_pack(
                select_interaction.user.id,
                chosen.id,
                guild_id=select_interaction.guild_id,
            )
            confirm_embed = self._build_pack_chosen_embed(
                chosen, smoked_count=updated.smoked_count
            )
            await select_interaction.response.edit_message(
                embed=confirm_embed, view=None
            )

        view = PackSelectView(
            author_id=interaction.user.id,
            packs=self.bot.packs.all_packs(),
            current_pack_id=current_pack_id,
            on_select=_on_selected,
        )
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
        view.message = await interaction.original_response()

    # ------------------------------------------------------------------ #
    # /cigarettes packs
    # ------------------------------------------------------------------ #

    @app_commands.command(
        name="packs",
        description="View the list of cigarette packs you can choose from.",
    )
    async def packs(self, interaction: discord.Interaction) -> None:
        await self._track("cigarettes packs", interaction)
        all_packs = self.bot.packs.all_packs()
        profile = await self.bot.repo.get_user(interaction.user.id)
        current_pack_id = profile.selected_pack if profile else None

        total_pages = max(1, math.ceil(len(all_packs) / PACKS_PER_PAGE))

        async def _render_page(page_idx: int) -> discord.Embed:
            start = page_idx * PACKS_PER_PAGE
            chunk = all_packs[start : start + PACKS_PER_PAGE]
            lines: list[str] = []
            for idx, pack in enumerate(chunk, start=start + 1):
                marker = " ★ *Selected*" if pack.id == current_pack_id else ""
                lines.append(
                    f"**{idx}. {pack.name}**{marker}\n"
                    f"{pack.origin} · *{pack.style}* — {pack.tagline}"
                )

            embed = discord.Embed(
                title="🚬 Available Cigarette Packs",
                description="\n\n".join(lines),
                color=COLOR_EMBER,
            )
            embed.set_footer(
                text=(
                    f"{len(all_packs)} packs available • "
                    f"Page {page_idx + 1}/{total_pages} • Use /cigarettes pick to select one"
                )
            )
            return embed

        first_embed = await _render_page(0)
        if total_pages == 1:
            await interaction.response.send_message(embed=first_embed)
            return

        view = PaginatorView(
            author_id=interaction.user.id,
            total_pages=total_pages,
            render_page=_render_page,
        )
        await interaction.response.send_message(embed=first_embed, view=view)
        view.message = await interaction.original_response()

    # ------------------------------------------------------------------ #
    # /cigarettes smoked
    # ------------------------------------------------------------------ #

    @app_commands.command(
        name="smoked",
        description="Check how many cigarettes you or another user has smoked.",
    )
    @app_commands.describe(user="User to check (defaults to yourself).")
    async def smoked(
        self, interaction: discord.Interaction, user: discord.User | None = None
    ) -> None:
        await self._track("cigarettes smoked", interaction)
        target = user or interaction.user
        profile = await self.bot.repo.get_user(target.id)

        if target.bot and profile is None:
            await interaction.response.send_message(
                f"**{target.display_name}** is a bot and doesn't smoke.",
                ephemeral=True,
            )
            return

        if profile is None:
            embed = discord.Embed(
                description=(
                    f"**{target.display_name}** hasn't smoked a single cigarette yet. "
                    "Sparkling clean lungs!"
                ),
                color=COLOR_SMOKE,
            )
            embed.set_author(
                name=f"{target.display_name}'s Smoking Stats",
                icon_url=target.display_avatar.url,
            )
            embed.set_footer(text="Run /cigarettes pick to grab a pack.")
            await interaction.response.send_message(embed=embed)
            return

        rank, total_ranked = await self.bot.repo.get_user_rank(target.id)
        favorite = await self.bot.repo.get_favorite_pack(target.id)

        active_pack_obj = self.bot.packs.get(profile.selected_pack)
        if active_pack_obj is not None:
            pack_value = f"**{active_pack_obj.name}**\n{active_pack_obj.origin} · {active_pack_obj.style}"
        else:
            pack_value = self.bot.packs.display_name(profile.selected_pack)

        rank_value = (
            f"{rank_badge(rank)} of **{total_ranked:,}**"
            if rank is not None
            else "Unranked"
        )

        embed = discord.Embed(
            color=COLOR_EMBER if profile.smoked_count > 0 else COLOR_SMOKE,
        )
        embed.set_author(
            name=f"{target.display_name}'s Smoking Stats",
            icon_url=target.display_avatar.url,
        )
        embed.add_field(
            name="Cigarettes Smoked",
            value=(
                f"**{profile.smoked_count:,}**\n"
                f"({format_packs_equivalent(profile.smoked_count)})"
            ),
            inline=True,
        )
        embed.add_field(
            name="Global Rank",
            value=rank_value,
            inline=True,
        )
        embed.add_field(
            name="Current Pack",
            value=pack_value,
            inline=True,
        )

        if favorite is not None:
            fav_id, fav_count = favorite
            embed.add_field(
                name="Favorite Pack",
                value=f"{self.bot.packs.display_name(fav_id)} ({fav_count:,})",
                inline=True,
            )

        embed.add_field(
            name="Last Smoked",
            value=discord_timestamp(profile.last_smoked_at, style="R"),
            inline=True,
        )

        if profile.reset_count > 0:
            embed.add_field(
                name="Lifetime / Resets",
                value=f"{profile.lifetime_smoked:,} total • {profile.reset_count:,} reset(s)",
                inline=True,
            )

        if profile.smoked_count == 0:
            embed.set_footer(text="Fresh lungs! Run /cigarettes smoke to light up.")

        await interaction.response.send_message(embed=embed)

    # ------------------------------------------------------------------ #
    # /cigarettes leaderboard
    # ------------------------------------------------------------------ #

    @app_commands.command(
        name="leaderboard",
        description="See the leaderboard of how many cigarettes everyone has smoked.",
    )
    @app_commands.describe(scope="Show global rankings (default) or only smokers from this server.")
    async def leaderboard(
        self,
        interaction: discord.Interaction,
        scope: Literal["global", "server"] = "global",
    ) -> None:
        await self._track("cigarettes leaderboard", interaction)

        guild_filter: int | None = None
        scope_label = "Global"
        if scope == "server":
            if interaction.guild_id is not None:
                guild_filter = interaction.guild_id
                guild_name = interaction.guild.name if interaction.guild is not None else ""
                scope_label = guild_name or "This Server"
            else:
                scope_label = "Global (DMs)"

        entries, total_ranked = await self.bot.repo.get_leaderboard(
            limit=LEADERBOARD_PER_PAGE,
            offset=0,
            guild_id=guild_filter,
        )

        if total_ranked == 0:
            embed = discord.Embed(
                title=f"🚬 Cigarette Leaderboard — {scope_label}",
                description=(
                    "Nobody has lit up yet! Run `/cigarettes smoke` to claim the **#1** spot."
                ),
                color=COLOR_SMOKE,
            )
            await interaction.response.send_message(embed=embed)
            return

        caller_profile = await self.bot.repo.get_user(interaction.user.id)
        caller_rank, _ = await self.bot.repo.get_user_rank(
            interaction.user.id, guild_id=guild_filter
        )
        total_pages = max(1, math.ceil(total_ranked / LEADERBOARD_PER_PAGE))

        if caller_rank is not None and caller_profile is not None:
            caller_footer = (
                f"Your rank: #{caller_rank} • {caller_profile.smoked_count:,} smoked"
            )
        else:
            caller_footer = "You're not ranked yet — run /cigarettes smoke!"

        def _format_entries(page_entries: list) -> str:
            if not page_entries:
                return "*No smokers on this page.*"
            lines: list[str] = []
            for entry in page_entries:
                pack_name = self.bot.packs.display_name(entry.selected_pack)
                you_tag = " *(you)*" if entry.user_id == interaction.user.id else ""
                lines.append(
                    f"{rank_badge(entry.rank)} <@{entry.user_id}>{you_tag} — "
                    f"**{entry.smoked_count:,}** smoked · *{pack_name}*"
                )
            return "\n".join(lines)

        async def _render_page(page_idx: int) -> discord.Embed:
            page_entries = (
                entries
                if page_idx == 0
                else (
                    await self.bot.repo.get_leaderboard(
                        limit=LEADERBOARD_PER_PAGE,
                        offset=page_idx * LEADERBOARD_PER_PAGE,
                        guild_id=guild_filter,
                    )
                )[0]
            )
            embed = discord.Embed(
                title=f"🚬 Cigarette Leaderboard — {scope_label}",
                description=_format_entries(page_entries),
                color=COLOR_EMBER,
            )
            embed.set_footer(
                text=f"{caller_footer} • Page {page_idx + 1}/{total_pages} ({total_ranked:,} smokers)"
            )
            return embed

        first_embed = await _render_page(0)
        if total_pages == 1:
            await interaction.response.send_message(
                embed=first_embed, allowed_mentions=discord.AllowedMentions.none()
            )
            return

        view = PaginatorView(
            author_id=interaction.user.id,
            total_pages=total_pages,
            render_page=_render_page,
        )
        await interaction.response.send_message(
            embed=first_embed,
            view=view,
            allowed_mentions=discord.AllowedMentions.none(),
        )
        view.message = await interaction.original_response()

    # ------------------------------------------------------------------ #
    # /cigarettes reset
    # ------------------------------------------------------------------ #

    @app_commands.command(
        name="reset",
        description="Reset your lungs (set your cigarettes smoked count back to 0).",
    )
    async def reset(self, interaction: discord.Interaction) -> None:
        await self._track("cigarettes reset", interaction)
        profile = await self.bot.repo.get_user(interaction.user.id)

        if profile is None or profile.smoked_count == 0:
            await interaction.response.send_message(
                "🫁 Your lungs are already spotless (**0** cigarettes smoked).",
                ephemeral=True,
            )
            return

        embed = discord.Embed(
            title="🫁 Reset Your Lungs?",
            description=(
                f"This will set your current cigarettes smoked count from "
                f"**{profile.smoked_count:,}** back to **0**.\n"
                "Your chosen cigarette pack will remain unchanged."
            ),
            color=COLOR_DANGER,
        )

        async def _confirm_reset(btn_interaction: discord.Interaction) -> None:
            res = await self.bot.repo.reset_lungs(btn_interaction.user.id)
            if res.was_reset:
                done_embed = discord.Embed(
                    title="🫁 Lungs Reset",
                    description=(
                        f"Fresh start! Your smoked count has been reset from "
                        f"**{res.previous_count:,}** to **0**."
                    ),
                    color=COLOR_SUCCESS,
                )
            else:
                done_embed = discord.Embed(
                    title="🫁 Already Spotless",
                    description="Your smoked count was already **0**.",
                    color=COLOR_SMOKE,
                )
            await btn_interaction.response.edit_message(embed=done_embed, view=None)

        view = ConfirmResetView(
            author_id=interaction.user.id,
            on_confirm=_confirm_reset,
        )
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
        view.message = await interaction.original_response()


async def setup(bot: MargaretBot) -> None:
    await bot.add_cog(CigarettesCog(bot))
