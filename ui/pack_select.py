from __future__ import annotations

from collections.abc import Awaitable, Callable

import discord

from utils.packs import Pack

PackSelectedCallback = Callable[[discord.Interaction, Pack], Awaitable[None]]
SmokeNowCallback = Callable[[discord.Interaction], Awaitable[None]]

MAX_SELECT_OPTIONS = 25


class _PackDropdown(discord.ui.Select["PackSelectView"]):
    def __init__(
        self,
        packs: list[Pack],
        *,
        current_pack_id: str | None,
        placeholder: str,
    ) -> None:
        options = [
            discord.SelectOption(
                label=pack.name[:100],
                value=pack.id,
                description=pack.select_description,
                default=(pack.id == current_pack_id),
            )
            for pack in packs
        ]
        super().__init__(
            placeholder=placeholder,
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        assert self.view is not None
        pack_id = self.values[0]
        await self.view.handle_selection(interaction, pack_id)


class PackSelectView(discord.ui.View):
    """Interactive dropdown for selecting a cigarette pack (supports >25 packs via paging)."""

    def __init__(
        self,
        *,
        author_id: int,
        packs: tuple[Pack, ...],
        current_pack_id: str | None,
        on_select: PackSelectedCallback,
        placeholder: str = "Choose a cigarette pack...",
        timeout: float = 120.0,
    ) -> None:
        super().__init__(timeout=timeout)
        self.author_id = author_id
        self._packs = packs
        self._by_id = {p.id: p for p in packs}
        self._current_pack_id = current_pack_id
        self._on_select = on_select
        self._placeholder = placeholder
        self._page = 0
        self._total_pages = max(1, (len(packs) + MAX_SELECT_OPTIONS - 1) // MAX_SELECT_OPTIONS)
        self.message: discord.Message | None = None
        self._rebuild_items()

    def _rebuild_items(self) -> None:
        self.clear_items()
        start = self._page * MAX_SELECT_OPTIONS
        page_packs = list(self._packs[start : start + MAX_SELECT_OPTIONS])
        self.add_item(
            _PackDropdown(
                page_packs,
                current_pack_id=self._current_pack_id,
                placeholder=self._placeholder,
            )
        )
        if self._total_pages > 1:
            prev_btn: discord.ui.Button[PackSelectView] = discord.ui.Button(
                label=f"Prev ({self._page + 1}/{self._total_pages})",
                style=discord.ButtonStyle.secondary,
                disabled=(self._page <= 0),
                row=1,
            )
            next_btn: discord.ui.Button[PackSelectView] = discord.ui.Button(
                label="Next",
                style=discord.ButtonStyle.secondary,
                disabled=(self._page >= self._total_pages - 1),
                row=1,
            )

            async def _go_prev(interaction: discord.Interaction) -> None:
                self._page = max(0, self._page - 1)
                self._rebuild_items()
                await interaction.response.edit_message(view=self)

            async def _go_next(interaction: discord.Interaction) -> None:
                self._page = min(self._total_pages - 1, self._page + 1)
                self._rebuild_items()
                await interaction.response.edit_message(view=self)

            prev_btn.callback = _go_prev
            next_btn.callback = _go_next
            self.add_item(prev_btn)
            self.add_item(next_btn)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Use `/cigarettes pick` to choose your own pack.",
                ephemeral=True,
            )
            return False
        return True

    async def handle_selection(self, interaction: discord.Interaction, pack_id: str) -> None:
        pack = self._by_id.get(pack_id)
        if pack is None:
            await interaction.response.send_message(
                "That pack is no longer available. Please run `/cigarettes pick` again.",
                ephemeral=True,
            )
            return
        self.stop()
        await self._on_select(interaction, pack)

    async def on_timeout(self) -> None:
        for item in self.children:
            if isinstance(item, (discord.ui.Button, discord.ui.Select)):
                item.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


class SmokeNowView(discord.ui.View):
    """One-click follow-up button offered after picking a pack from /cigarettes smoke."""

    def __init__(
        self,
        *,
        author_id: int,
        pack_name: str,
        on_smoke: SmokeNowCallback,
        timeout: float = 60.0,
    ) -> None:
        super().__init__(timeout=timeout)
        self.author_id = author_id
        self._on_smoke = on_smoke
        self.smoke_button.label = f"Light up a {pack_name}"[:80]
        self.message: discord.Message | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Run `/cigarettes smoke` to light up your own cigarette!",
                ephemeral=True,
            )
            return False
        return True

    @discord.ui.button(label="Light up now", style=discord.ButtonStyle.primary, emoji="🚬")
    async def smoke_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button[SmokeNowView],
    ) -> None:
        button.disabled = True
        self.stop()
        await interaction.response.edit_message(view=self)
        await self._on_smoke(interaction)

    async def on_timeout(self) -> None:
        for item in self.children:
            if isinstance(item, discord.ui.Button):
                item.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass
