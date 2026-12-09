from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest

from bot import MargaretBot
from config import PROJECT_ROOT, Settings
from ui.confirm_reset import ConfirmResetView
from ui.pack_select import PackSelectView


def _make_user(user_id: int, name: str = "Smoker", *, bot: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        id=user_id,
        display_name=name,
        name=name,
        bot=bot,
        display_avatar=SimpleNamespace(url="https://cdn.discordapp.com/embed/avatars/0.png"),
    )


def _make_interaction(
    user: SimpleNamespace,
    *,
    guild_id: int | None = 555,
    guild_name: str = "Test Guild",
) -> SimpleNamespace:
    responded = {"done": False}
    response = SimpleNamespace(
        is_done=lambda: responded["done"],
        send_message=AsyncMock(),
        edit_message=AsyncMock(),
        defer=AsyncMock(),
    )

    async def _mark_send(*args, **kwargs):
        responded["done"] = True

    async def _mark_defer(*args, **kwargs):
        responded["done"] = True

    response.send_message.side_effect = _mark_send
    response.defer.side_effect = _mark_defer

    followup = SimpleNamespace(send=AsyncMock(return_value=SimpleNamespace(edit=AsyncMock())))
    guild = SimpleNamespace(id=guild_id, name=guild_name, member_count=42) if guild_id else None
    return SimpleNamespace(
        user=user,
        guild_id=guild_id,
        guild=guild,
        response=response,
        followup=followup,
        message=SimpleNamespace(edit=AsyncMock()),
        original_response=AsyncMock(return_value=SimpleNamespace(edit=AsyncMock())),
    )


@pytest.fixture
async def bot_with_cogs(tmp_path: Path) -> MargaretBot:
    settings = Settings(
        discord_token="dummy",
        dev_user_ids=frozenset({9999}),
        dev_guild_id=7777,
        db_path=tmp_path / "test_margaret.db",
        packs_path=PROJECT_ROOT / "data" / "packs.json",
        smoke_cooldown_seconds=7.5,
        sync_commands_on_startup=False,
        log_level="WARNING",
    )
    bot = MargaretBot(settings)
    await bot.repo.connect()
    await bot.load_extension("cogs.cigarettes")
    await bot.load_extension("cogs.dev")
    try:
        yield bot
    finally:
        await bot.close()


async def test_cigarettes_commands_end_to_end(bot_with_cogs: MargaretBot) -> None:
    cog = bot_with_cogs.get_cog("CigarettesCog")
    assert cog is not None
    assert type(cog).__name__ == "CigarettesCog"

    user = _make_user(1001, "Alice")

    # 1. /cigarettes smoke with NO pack -> prompts pack picker, no cooldown set
    inter_no_pack = _make_interaction(user)
    await cog.smoke.callback(cog, inter_no_pack)
    inter_no_pack.response.send_message.assert_awaited_once()
    kwargs = inter_no_pack.response.send_message.call_args.kwargs
    assert kwargs["ephemeral"] is True
    assert isinstance(kwargs["view"], PackSelectView)
    assert cog.cooldowns.remaining(user.id) == 0.0

    # 2. /cigarettes pick "Marlboro Red"
    inter_pick = _make_interaction(user)
    await cog.pick.callback(cog, inter_pick, pack="Marlboro Red")
    profile = await bot_with_cogs.repo.get_user(user.id)
    assert profile is not None
    assert profile.selected_pack == "marlboro_red"

    # 3. /cigarettes smoke -> increments count to 1 & sends public embed
    inter_smoke = _make_interaction(user)
    await cog.smoke.callback(cog, inter_smoke)
    inter_smoke.response.send_message.assert_awaited_once()
    smoke_kwargs = inter_smoke.response.send_message.call_args.kwargs
    assert isinstance(smoke_kwargs["embed"], discord.Embed)
    assert smoke_kwargs["embed"].author.name == "🚬 Alice lit up a marlboro red for the 1st time"
    assert smoke_kwargs["embed"].description is None
    assert smoke_kwargs["embed"].fields == []
    assert smoke_kwargs["embed"].footer.text is None
    assert "ephemeral" not in smoke_kwargs
    profile = await bot_with_cogs.repo.get_user(user.id)
    assert profile is not None and profile.smoked_count == 1

    # 4. Immediate second /cigarettes smoke -> blocked by 7.5s cooldown
    inter_cd = _make_interaction(user)
    await cog.smoke.callback(cog, inter_cd)
    cd_args = inter_cd.response.send_message.call_args
    assert cd_args.kwargs["ephemeral"] is True
    assert "wait" in cd_args.args[0].lower()
    profile = await bot_with_cogs.repo.get_user(user.id)
    assert profile is not None and profile.smoked_count == 1

    # 5. /cigarettes packs -> highlights Marlboro Red as selected
    inter_packs = _make_interaction(user)
    await cog.packs.callback(cog, inter_packs)
    packs_embed = inter_packs.response.send_message.call_args.kwargs["embed"]
    assert "Marlboro Red** ★ *Selected*" in (packs_embed.description or "")

    # 6. /cigarettes smoked -> displays stats for Alice
    inter_smoked = _make_interaction(user)
    await cog.smoked.callback(cog, inter_smoked, user=None)
    smoked_embed = inter_smoked.response.send_message.call_args.kwargs["embed"]
    assert any("1" in f.value for f in smoked_embed.fields)

    # 7. /cigarettes leaderboard -> includes Alice at rank 1
    inter_lb = _make_interaction(user)
    await cog.leaderboard.callback(cog, inter_lb, scope="global")
    lb_embed = inter_lb.response.send_message.call_args.kwargs["embed"]
    assert f"<@{user.id}>" in (lb_embed.description or "")

    # 8. /cigarettes reset -> sends ConfirmResetView, confirming resets count to 0
    inter_reset = _make_interaction(user)
    await cog.reset.callback(cog, inter_reset)
    reset_view = inter_reset.response.send_message.call_args.kwargs["view"]
    assert isinstance(reset_view, ConfirmResetView)

    confirm_inter = _make_interaction(user)
    await reset_view._on_confirm(confirm_inter)
    profile_after = await bot_with_cogs.repo.get_user(user.id)
    assert profile_after is not None and profile_after.smoked_count == 0
    assert profile_after.reset_count == 1


async def test_dev_commands_authorization_and_execution(bot_with_cogs: MargaretBot) -> None:
    cog = bot_with_cogs.get_cog("DevCog")
    assert cog is not None
    assert type(cog).__name__ == "DevCog"

    dev_user = _make_user(9999, "DevOwner")
    regular_user = _make_user(1234, "Regular")

    # Non-developer is rejected ephemerally (avoid real HTTP owner check by mocking is_owner)
    bot_with_cogs.is_owner = AsyncMock(return_value=False)
    inter_denied = _make_interaction(regular_user)
    assert await cog.interaction_check(inter_denied) is False
    inter_denied.response.send_message.assert_awaited_once()
    assert inter_denied.response.send_message.call_args.kwargs["ephemeral"] is True

    # Developer passes check
    inter_allowed = _make_interaction(dev_user)
    assert await cog.interaction_check(inter_allowed) is True

    # Seed one smoked cigarette so overview/db have data
    await bot_with_cogs.repo.record_smoke(1001, "chunghwa", guild_id=555)

    # /dev overview
    inter_ov = _make_interaction(dev_user)
    await cog.overview.callback(cog, inter_ov)
    ov_embed = inter_ov.followup.send.call_args.kwargs["embed"]
    assert "Overview" in (ov_embed.title or "")
    assert inter_ov.followup.send.call_args.kwargs["ephemeral"] is True

    # /dev process
    inter_proc = _make_interaction(dev_user)
    await cog.process.callback(cog, inter_proc)
    proc_embed = inter_proc.followup.send.call_args.kwargs["embed"]
    field_names = {f.name for f in proc_embed.fields}
    assert {"Latency", "Memory", "CPU & Runtime", "Uptime & Environment"} <= field_names
    assert inter_proc.followup.send.call_args.kwargs["ephemeral"] is True

    # /dev db (recent_users + user view)
    inter_db = _make_interaction(dev_user)
    await cog.db_inspect.callback(cog, inter_db, view="recent_users", user=None, limit=10)
    db_embed = inter_db.followup.send.call_args.kwargs["embed"]
    assert "1001" in (db_embed.description or "")

    # /dev reload packs
    inter_reload = _make_interaction(dev_user)
    await cog.reload.callback(cog, inter_reload, target="packs")
    reload_embed = inter_reload.followup.send.call_args.kwargs["embed"]
    assert "12" in (reload_embed.description or "")

    # /dev backup
    inter_backup = _make_interaction(dev_user)
    await cog.backup.callback(cog, inter_backup)
    backup_kwargs = inter_backup.followup.send.call_args.kwargs
    assert backup_kwargs["ephemeral"] is True
    assert isinstance(backup_kwargs["file"], discord.File)
    backup_kwargs["file"].close()


async def test_user_install_contexts_for_cigarettes_commands(bot_with_cogs: MargaretBot) -> None:
    cog = bot_with_cogs.get_cog("CigarettesCog")
    assert cog is not None

    alice = _make_user(2001, "Alice")
    bob = _make_user(2002, "Bob")

    # Seed smokes in two separate external servers (bot not a member of either)
    await bot_with_cogs.repo.record_smoke(alice.id, "marlboro_red", guild_id=8881)
    await bot_with_cogs.repo.record_smoke(bob.id, "camel_filters", guild_id=8882)

    # 1. Server leaderboard via user install where interaction.guild is None
    inter_no_guild_obj = _make_interaction(alice, guild_id=8881)
    inter_no_guild_obj.guild = None
    await cog.leaderboard.callback(cog, inter_no_guild_obj, scope="server")
    embed_none = inter_no_guild_obj.response.send_message.call_args.kwargs["embed"]
    assert embed_none.title == "🚬 Leaderboard · This Server"
    assert f"<@{alice.id}>" in (embed_none.description or "")
    assert f"<@{bob.id}>" not in (embed_none.description or "")

    # 2. Server leaderboard via user install where interaction.guild is an unavailable Guild (name == "")
    inter_unavailable_guild = _make_interaction(alice, guild_id=8881, guild_name="")
    await cog.leaderboard.callback(cog, inter_unavailable_guild, scope="server")
    embed_empty = inter_unavailable_guild.response.send_message.call_args.kwargs["embed"]
    assert embed_empty.title == "🚬 Leaderboard · This Server"
    assert f"<@{alice.id}>" in (embed_empty.description or "")
    assert f"<@{bob.id}>" not in (embed_empty.description or "")

    # 3. Server leaderboard in a DM / Group DM (guild_id is None) falls back to Global (DMs)
    inter_dm = _make_interaction(alice, guild_id=None)
    await cog.leaderboard.callback(cog, inter_dm, scope="server")
    embed_dm = inter_dm.response.send_message.call_args.kwargs["embed"]
    assert embed_dm.title == "🚬 Leaderboard · Global (DMs)"
    assert f"<@{alice.id}>" in (embed_dm.description or "")
    assert f"<@{bob.id}>" in (embed_dm.description or "")

    # 4. Pack picker follow-up in a DM uses original_response() for SmokeNowView.message
    charlie = _make_user(2003, "Charlie")
    inter_dm_smoke = _make_interaction(charlie, guild_id=None)
    await cog.smoke.callback(cog, inter_dm_smoke)
    picker_view = inter_dm_smoke.response.send_message.call_args.kwargs["view"]
    assert isinstance(picker_view, PackSelectView)

    select_inter = _make_interaction(charlie, guild_id=None)
    await picker_view.handle_selection(select_inter, "marlboro_red")
    select_inter.original_response.assert_awaited_once()
    smoke_now_view = select_inter.response.edit_message.call_args.kwargs["view"]
    assert smoke_now_view.message is select_inter.original_response.return_value


async def test_smoke_embed_ordinal_progression_and_reset(bot_with_cogs: MargaretBot) -> None:
    cog = bot_with_cogs.get_cog("CigarettesCog")
    assert cog is not None

    bob = _make_user(3001, "Bob")
    await cog.pick.callback(cog, _make_interaction(bob), pack="Marlboro Red")

    # 1st smoke
    inter_1 = _make_interaction(bob)
    await cog.smoke.callback(cog, inter_1)
    assert (
        inter_1.response.send_message.call_args.kwargs["embed"].author.name
        == "🚬 Bob lit up a marlboro red for the 1st time"
    )

    # 2nd smoke
    cog.cooldowns.reset(bob.id)
    inter_2 = _make_interaction(bob)
    await cog.smoke.callback(cog, inter_2)
    assert (
        inter_2.response.send_message.call_args.kwargs["embed"].author.name
        == "🚬 Bob lit up a marlboro red for the 2nd time"
    )

    # Switch pack -> 3rd overall smoke
    await cog.pick.callback(cog, _make_interaction(bob), pack="Benson & Hedges Gold")
    cog.cooldowns.reset(bob.id)
    inter_3 = _make_interaction(bob)
    await cog.smoke.callback(cog, inter_3)
    assert (
        inter_3.response.send_message.call_args.kwargs["embed"].author.name
        == "🚬 Bob lit up a benson & hedges gold for the 3rd time"
    )

    # 4th smoke
    cog.cooldowns.reset(bob.id)
    inter_4 = _make_interaction(bob)
    await cog.smoke.callback(cog, inter_4)
    assert (
        inter_4.response.send_message.call_args.kwargs["embed"].author.name
        == "🚬 Bob lit up a benson & hedges gold for the 4th time"
    )

    # Reset smoked count -> next smoke is 1st again
    await bot_with_cogs.repo.reset_lungs(bob.id)
    cog.cooldowns.reset(bob.id)
    inter_reset_smoke = _make_interaction(bob)
    await cog.smoke.callback(cog, inter_reset_smoke)
    assert (
        inter_reset_smoke.response.send_message.call_args.kwargs["embed"].author.name
        == "🚬 Bob lit up a benson & hedges gold for the 1st time"
    )
