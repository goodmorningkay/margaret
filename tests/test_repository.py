from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from db.repository import Repository


@pytest.fixture
async def repo() -> Repository:
    r = Repository(":memory:")
    await r.connect()
    try:
        yield r
    finally:
        await r.close()


async def test_pick_smoke_switch_and_reset_flow(repo: Repository) -> None:
    user_id = 1001

    assert await repo.get_user(user_id) is None

    # Pick initial pack
    profile = await repo.set_selected_pack(user_id, "chunghwa", guild_id=500)
    assert profile.selected_pack == "chunghwa"
    assert profile.smoked_count == 0
    assert profile.lifetime_smoked == 0

    # Smoke twice
    s1 = await repo.record_smoke(user_id, "chunghwa", guild_id=500)
    s2 = await repo.record_smoke(user_id, "chunghwa", guild_id=500)
    assert s1.smoked_count == 1
    assert s2.smoked_count == 2
    assert s2.lifetime_smoked == 2
    assert s2.pack_smoked_count == 2

    # Switch pack — smoked count is preserved
    switched = await repo.set_selected_pack(user_id, "seven_stars", guild_id=500)
    assert switched.selected_pack == "seven_stars"
    assert switched.smoked_count == 2

    # Smoke new pack
    s3 = await repo.record_smoke(user_id, "seven_stars", guild_id=500)
    assert s3.smoked_count == 3
    assert s3.pack_smoked_count == 1

    # Favorite pack should still be chunghwa (2 > 1)
    assert await repo.get_favorite_pack(user_id) == ("chunghwa", 2)

    # Reset lungs
    reset_res = await repo.reset_lungs(user_id)
    assert reset_res.was_reset is True
    assert reset_res.previous_count == 3
    assert reset_res.reset_count == 1

    after_reset = await repo.get_user(user_id)
    assert after_reset is not None
    assert after_reset.smoked_count == 0
    assert after_reset.lifetime_smoked == 3
    assert after_reset.selected_pack == "seven_stars"
    assert after_reset.reset_count == 1

    # Resetting again when already 0 is a no-op
    second_reset = await repo.reset_lungs(user_id)
    assert second_reset.was_reset is False
    assert second_reset.previous_count == 0
    assert second_reset.reset_count == 1


async def test_concurrent_smokes_are_atomic(repo: Repository) -> None:
    user_id = 2002
    await repo.set_selected_pack(user_id, "marlboro_red")

    results = await asyncio.gather(
        *[repo.record_smoke(user_id, "marlboro_red") for _ in range(15)]
    )
    assert sorted(r.smoked_count for r in results) == list(range(1, 16))

    profile = await repo.get_user(user_id)
    assert profile is not None
    assert profile.smoked_count == 15
    assert profile.lifetime_smoked == 15


async def test_global_and_server_leaderboards_and_ranks(repo: Repository) -> None:
    # Guild A: users 1 (5 cigs), 2 (2 cigs)
    # Guild B: users 3 (4 cigs), 4 (0 cigs - picked pack only)
    for _ in range(5):
        await repo.record_smoke(1, "marlboro_red", guild_id=10)
    for _ in range(2):
        await repo.record_smoke(2, "newport_menthol", guild_id=10)
    for _ in range(4):
        await repo.record_smoke(3, "peace", guild_id=20)
    await repo.set_selected_pack(4, "mayfair_blue", guild_id=20)

    # Global leaderboard excludes 0-count users
    global_entries, global_total = await repo.get_leaderboard(limit=10, offset=0)
    assert global_total == 3
    assert [(e.rank, e.user_id, e.smoked_count) for e in global_entries] == [
        (1, 1, 5),
        (2, 3, 4),
        (3, 2, 2),
    ]

    # Pagination
    page2, _ = await repo.get_leaderboard(limit=2, offset=2)
    assert [(e.rank, e.user_id) for e in page2] == [(3, 2)]

    # Guild A leaderboard
    guild_a, total_a = await repo.get_leaderboard(limit=10, offset=0, guild_id=10)
    assert total_a == 2
    assert [(e.rank, e.user_id) for e in guild_a] == [(1, 1), (2, 2)]

    # User ranks
    assert await repo.get_user_rank(3) == (2, 3)
    assert await repo.get_user_rank(2, guild_id=10) == (2, 2)
    assert await repo.get_user_rank(3, guild_id=10) == (None, 2)
    assert await repo.get_user_rank(4) == (None, 3)


async def test_dev_overview_command_stats_and_file_backup(tmp_path: Path) -> None:
    db_file = tmp_path / "margaret.db"
    repo = Repository(db_file)
    await repo.connect()
    try:
        await repo.record_smoke(101, "chunghwa", guild_id=900)
        await repo.record_smoke(101, "chunghwa", guild_id=900)
        await repo.record_smoke(102, "camel_unfiltered", guild_id=900)
        await repo.set_selected_pack(103, "parliament_lights", guild_id=901)
        await repo.record_command_usage("cigarettes smoke")
        await repo.record_command_usage("cigarettes smoke")
        await repo.record_command_usage("cigarettes pick")

        latency = await repo.ping_db_ms()
        assert latency >= 0.0

        overview = await repo.get_overview()
        assert overview.journal_mode == "WAL"
        assert overview.total_file_bytes > 0
        assert overview.table_counts.users == 3
        assert overview.table_counts.pack_usage == 2
        assert overview.table_counts.user_guilds == 3
        assert overview.table_counts.command_stats == 2
        assert overview.active_smokers == 2
        assert overview.users_with_pack == 3
        assert overview.active_24h == 2
        assert overview.total_current_smoked == 3
        assert overview.total_lifetime_smoked == 3
        assert overview.total_command_runs == 3
        assert overview.top_packs[0].pack_id == "chunghwa"
        assert overview.top_packs[0].total_smoked == 2

        guild_counts = await repo.get_guild_user_counts()
        assert guild_counts == {900: 2, 901: 1}

        # Online backup creates a readable independent SQLite copy
        backup_file = tmp_path / "backup.db"
        await repo.create_backup(backup_file)
        assert backup_file.exists()
        assert backup_file.stat().st_size > 0

        backup_repo = Repository(backup_file)
        await backup_repo.connect()
        try:
            u101 = await backup_repo.get_user(101)
            assert u101 is not None
            assert u101.smoked_count == 2
        finally:
            await backup_repo.close()
    finally:
        await repo.close()
