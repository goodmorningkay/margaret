from __future__ import annotations

from collections.abc import Awaitable, Callable

import discord

from utils.formatting import COLOR_SMOKE

ConfirmCallback = Callable[[discord.Interaction], Awaitable[None]]


class ConfirmResetView(discord.ui.View):
    """Confirmation dialog for /cigarettes reset to prevent accidental wipes."""

    def __init__(
        self,
        *,
        author_id: int,
        on_confirm: ConfirmCallback,
        timeout: float = 60.0,
    ) -> None:
        super().__init__(timeout=timeout)
        self.author_id = author_id
        self._on_confirm = on_confirm
        self.message: discord.Message | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "This confirmation belongs to someone else.",
                ephemeral=True,
            )
            return False
        return True

    def _disable_all(self) -> None:
        for item in self.children:
            if isinstance(item, discord.ui.Button):
                item.disabled = True

    @discord.ui.button(label="Reset My Lungs", style=discord.ButtonStyle.danger, emoji="🫁")
    async def confirm_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button[ConfirmResetView],
    ) -> None:
        self._disable_all()
        self.stop()
        await self._on_confirm(interaction)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button[ConfirmResetView],
    ) -> None:
        self._disable_all()
        self.stop()
        embed = discord.Embed(
            title="Reset Cancelled",
            description="Your cigarette count was left untouched.",
            color=COLOR_SMOKE,
        )
        await interaction.response.edit_message(embed=embed, view=self)

    async def on_timeout(self) -> None:
        self._disable_all()
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass
