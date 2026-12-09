from __future__ import annotations

from collections.abc import Awaitable, Callable

import discord

PageRenderer = Callable[[int], Awaitable[discord.Embed]]


class PaginatorView(discord.ui.View):
    """Lightweight Prev/Next paginator locked to the invoking user."""

    def __init__(
        self,
        *,
        author_id: int,
        total_pages: int,
        render_page: PageRenderer,
        timeout: float = 120.0,
    ) -> None:
        super().__init__(timeout=timeout)
        self.author_id = author_id
        self.total_pages = max(1, total_pages)
        self.current_page = 0
        self._render_page = render_page
        self.message: discord.Message | None = None
        self._sync_buttons()

    def _sync_buttons(self) -> None:
        self.prev_button.disabled = self.current_page <= 0
        self.next_button.disabled = self.current_page >= self.total_pages - 1
        self.page_indicator.label = f"Page {self.current_page + 1} / {self.total_pages}"

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Only the person who ran this command can flip pages.",
                ephemeral=True,
            )
            return False
        return True

    @discord.ui.button(label="Previous", style=discord.ButtonStyle.secondary, emoji="◀️")
    async def prev_button(
        self, interaction: discord.Interaction, button: discord.ui.Button[PaginatorView]
    ) -> None:
        if self.current_page > 0:
            self.current_page -= 1
        self._sync_buttons()
        embed = await self._render_page(self.current_page)
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="Page 1 / 1", style=discord.ButtonStyle.secondary, disabled=True)
    async def page_indicator(
        self, interaction: discord.Interaction, button: discord.ui.Button[PaginatorView]
    ) -> None:
        await interaction.response.defer()

    @discord.ui.button(label="Next", style=discord.ButtonStyle.secondary, emoji="▶️")
    async def next_button(
        self, interaction: discord.Interaction, button: discord.ui.Button[PaginatorView]
    ) -> None:
        if self.current_page < self.total_pages - 1:
            self.current_page += 1
        self._sync_buttons()
        embed = await self._render_page(self.current_page)
        await interaction.response.edit_message(embed=embed, view=self)

    async def on_timeout(self) -> None:
        for item in self.children:
            if isinstance(item, (discord.ui.Button, discord.ui.Select)):
                item.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass
