from __future__ import annotations

from typing import TYPE_CHECKING

from discord import app_commands
import discord
from discord.ext import commands

from utils.formatting import COLOR_SMOKE

if TYPE_CHECKING:
    from bot import MargaretBot

@app_commands.allowed_installs(guilds=True, users=True)
@app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
class MiscCog(
    commands.GroupCog,
    group_name="misc",
    group_description="Miscellaneous commands for Margaret",
):
    """Miscellaneous commands for Margaret for information."""

    def __init__(self, bot: MargaretBot) -> None:
        super().__init__()
        self.bot = bot

    @app_commands.command(
        name="about",
        description="Simple information about Margaret",
    )
    async def about(self, interaction: discord.Interaction) -> None:
        embed = discord.Embed(colour=COLOR_SMOKE)
        embed.description = "Margaret is a Discord bot created by `goodmorningkay` as a suggestion inspired by Sora's vape commands, but for cigarettes."
        embed.add_field(
            name="Need help or have any suggestions?",
            value="[Join our Discord and we'll gladly help or listen.](https://discord.gg/hunZEeePwW)"
        )
        embed.set_author(name="Margaret", icon_url=self.bot.user.avatar.url)  # type: ignore
        await interaction.response.send_message(embed=embed, ephemeral=True)

async def setup(bot: MargaretBot) -> None:
    await bot.add_cog(MiscCog(bot))
