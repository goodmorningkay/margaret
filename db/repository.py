from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import aiosqlite

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def utc_now() -> datetime:
    return datetime.now(UTC)


def format_utc_iso(dt: datetime) -> str:
    """Format UTC datetime with fixed-width fractional seconds for SQLite sorting."""
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def parse_utc_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    return datetime.fromisoformat(normalized).astimezone(UTC)


@dataclass(frozen=True, slots=True)
class UserProfile:
    user_id: int
    selected_pack: str | None
    smoked_count: int
    lifetime_smoked: int
    reset_count: int
    last_smoked_at: datetime | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class SmokeResult:
    user_id: int
    pack_id: str
    smoked_count: int
    lifetime_smoked: int
    pack_smoked_count: int
    last_smoked_at: datetime


@dataclass(frozen=True, slots=True)
class ResetResult:
    user_id: int
    previous_count: int
    reset_count: int
    was_reset: bool


@dataclass(frozen=True, slots=True)
class LeaderboardEntry:
    rank: int
    user_id: int
    selected_pack: str | None
    smoked_count: int
    lifetime_smoked: int


@dataclass(frozen=True, slots=True)
class PackTotal:
    pack_id: str
    total_smoked: int
    unique_smokers: int


@dataclass(frozen=True, slots=True)
class CommandStat:
    command_name: str
    usage_count: int
    last_used_at: datetime


@dataclass(frozen=True, slots=True)
class TableCounts:
    users: int
    pack_usage: int
    user_guilds: int
    command_stats: int

    @property
    def total_rows(self) -> int:
        return self.users + self.pack_usage + self.user_guilds + self.command_stats


@dataclass(frozen=True, slots=True)
class DatabaseOverview:
    db_path: str
    journal_mode: str
    main_file_bytes: int
    wal_file_bytes: int
    total_file_bytes: int
    table_counts: TableCounts
    active_smokers: int
    users_with_pack: int
    active_24h: int
    active_7d: int
    total_current_smoked: int
    total_lifetime_smoked: int
    total_resets: int
    total_command_runs: int
    top_packs: tuple[PackTotal, ...]
    top_commands: tuple[CommandStat, ...]


def _row_to_profile(row: aiosqlite.Row) -> UserProfile:
    return UserProfile(
        user_id=int(row["user_id"]),
        selected_pack=row["selected_pack"],
        smoked_count=int(row["smoked_count"]),
        lifetime_smoked=int(row["lifetime_smoked"]),
        reset_count=int(row["reset_count"]),
        last_smoked_at=parse_utc_iso(row["last_smoked_at"]),
        created_at=parse_utc_iso(row["created_at"]) or utc_now(),
        updated_at=parse_utc_iso(row["updated_at"]) or utc_now(),
    )


class Repository:
    """Async SQLite data access layer for Margaret."""

    def __init__(self, db_path: Path | str) -> None:
        self._db_target: str = str(db_path)
        self._db_path: Path | None = (
            None if self._db_target == ":memory:" else Path(db_path)
        )
        self._conn: aiosqlite.Connection | None = None
        self._write_lock = asyncio.Lock()

    @property
    def db_path(self) -> Path | None:
        return self._db_path

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Repository is not connected. Call connect() first.")
        return self._conn

    async def connect(self) -> None:
        if self._conn is not None:
            return

        if self._db_path is not None:
            self._db_path.parent.mkdir(parents=True, exist_ok=True)

        conn = await aiosqlite.connect(self._db_target)
        conn.row_factory = aiosqlite.Row

        await conn.execute("PRAGMA foreign_keys = ON;")
        await conn.execute("PRAGMA busy_timeout = 5000;")
        if self._db_path is not None:
            await conn.execute("PRAGMA journal_mode = WAL;")
            await conn.execute("PRAGMA synchronous = NORMAL;")

        schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
        await conn.executescript(schema_sql)
        await conn.commit()
        self._conn = conn

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    async def ping_db_ms(self) -> float:
        start = time.perf_counter()
        async with self.conn.execute("SELECT 1") as cursor:
            await cursor.fetchone()
        return (time.perf_counter() - start) * 1000.0

    async def get_user(self, user_id: int) -> UserProfile | None:
        async with self.conn.execute(
            """
            SELECT user_id, selected_pack, smoked_count, lifetime_smoked,
                   reset_count, last_smoked_at, created_at, updated_at
            FROM users
            WHERE user_id = ?
            """,
            (user_id,),
        ) as cursor:
            row = await cursor.fetchone()
        return _row_to_profile(row) if row is not None else None

    async def record_user_guild(self, guild_id: int, user_id: int) -> None:
        """Record that a user interacted in a guild (for server leaderboard support)."""
        now_iso = format_utc_iso(utc_now())
        async with self._write_lock:
            await self.conn.execute(
                """
                INSERT INTO users (user_id, created_at, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO NOTHING
                """,
                (user_id, now_iso, now_iso),
            )
            await self.conn.execute(
                """
                INSERT INTO user_guilds (guild_id, user_id, last_seen_at)
                VALUES (?, ?, ?)
                ON CONFLICT(guild_id, user_id) DO UPDATE SET
                    last_seen_at = excluded.last_seen_at
                """,
                (guild_id, user_id, now_iso),
            )
            await self.conn.commit()

    async def set_selected_pack(
        self,
        user_id: int,
        pack_id: str,
        *,
        guild_id: int | None = None,
    ) -> UserProfile:
        """Set or change a user's active cigarette pack without altering smoked count."""
        now_iso = format_utc_iso(utc_now())
        async with self._write_lock:
            await self.conn.execute(
                """
                INSERT INTO users (user_id, selected_pack, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    selected_pack = excluded.selected_pack,
                    updated_at = excluded.updated_at
                """,
                (user_id, pack_id, now_iso, now_iso),
            )
            if guild_id is not None:
                await self.conn.execute(
                    """
                    INSERT INTO user_guilds (guild_id, user_id, last_seen_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(guild_id, user_id) DO UPDATE SET
                        last_seen_at = excluded.last_seen_at
                    """,
                    (guild_id, user_id, now_iso),
                )
            await self.conn.commit()

        profile = await self.get_user(user_id)
        assert profile is not None
        return profile

    async def record_smoke(
        self,
        user_id: int,
        pack_id: str,
        *,
        guild_id: int | None = None,
    ) -> SmokeResult:
        """Atomically record a smoked cigarette and return updated counts."""
        now = utc_now()
        now_iso = format_utc_iso(now)

        async with self._write_lock:
            await self.conn.execute(
                """
                INSERT INTO users (
                    user_id, selected_pack, smoked_count, lifetime_smoked,
                    last_smoked_at, created_at, updated_at
                )
                VALUES (?, ?, 1, 1, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    selected_pack = excluded.selected_pack,
                    smoked_count = users.smoked_count + 1,
                    lifetime_smoked = users.lifetime_smoked + 1,
                    last_smoked_at = excluded.last_smoked_at,
                    updated_at = excluded.updated_at
                """,
                (user_id, pack_id, now_iso, now_iso, now_iso),
            )
            await self.conn.execute(
                """
                INSERT INTO pack_usage (user_id, pack_id, count)
                VALUES (?, ?, 1)
                ON CONFLICT(user_id, pack_id) DO UPDATE SET
                    count = pack_usage.count + 1
                """,
                (user_id, pack_id),
            )
            if guild_id is not None:
                await self.conn.execute(
                    """
                    INSERT INTO user_guilds (guild_id, user_id, last_seen_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(guild_id, user_id) DO UPDATE SET
                        last_seen_at = excluded.last_seen_at
                    """,
                    (guild_id, user_id, now_iso),
                )
            await self.conn.commit()

            async with self.conn.execute(
                """
                SELECT u.smoked_count, u.lifetime_smoked, p.count AS pack_count
                FROM users u
                JOIN pack_usage p ON p.user_id = u.user_id AND p.pack_id = ?
                WHERE u.user_id = ?
                """,
                (pack_id, user_id),
            ) as cursor:
                row = await cursor.fetchone()

        assert row is not None
        return SmokeResult(
            user_id=user_id,
            pack_id=pack_id,
            smoked_count=int(row["smoked_count"]),
            lifetime_smoked=int(row["lifetime_smoked"]),
            pack_smoked_count=int(row["pack_count"]),
            last_smoked_at=now,
        )

    async def reset_lungs(self, user_id: int) -> ResetResult:
        """Reset a user's current smoked count to 0, tracking total resets."""
        now_iso = format_utc_iso(utc_now())
        async with self._write_lock:
            async with self.conn.execute(
                "SELECT smoked_count, reset_count FROM users WHERE user_id = ?",
                (user_id,),
            ) as cursor:
                row = await cursor.fetchone()

            if row is None or int(row["smoked_count"]) == 0:
                existing_resets = int(row["reset_count"]) if row is not None else 0
                return ResetResult(
                    user_id=user_id,
                    previous_count=0,
                    reset_count=existing_resets,
                    was_reset=False,
                )

            previous = int(row["smoked_count"])
            new_resets = int(row["reset_count"]) + 1
            await self.conn.execute(
                """
                UPDATE users
                SET smoked_count = 0,
                    reset_count = ?,
                    updated_at = ?
                WHERE user_id = ?
                """,
                (new_resets, now_iso, user_id),
            )
            await self.conn.commit()

        return ResetResult(
            user_id=user_id,
            previous_count=previous,
            reset_count=new_resets,
            was_reset=True,
        )

    async def get_favorite_pack(self, user_id: int) -> tuple[str, int] | None:
        async with self.conn.execute(
            """
            SELECT pack_id, count
            FROM pack_usage
            WHERE user_id = ? AND count > 0
            ORDER BY count DESC, pack_id ASC
            LIMIT 1
            """,
            (user_id,),
        ) as cursor:
            row = await cursor.fetchone()
        if row is None:
            return None
        return str(row["pack_id"]), int(row["count"])

    async def get_user_pack_breakdown(
        self, user_id: int, *, limit: int = 10
    ) -> list[tuple[str, int]]:
        async with self.conn.execute(
            """
            SELECT pack_id, count
            FROM pack_usage
            WHERE user_id = ? AND count > 0
            ORDER BY count DESC, pack_id ASC
            LIMIT ?
            """,
            (user_id, limit),
        ) as cursor:
            rows = await cursor.fetchall()
        return [(str(r["pack_id"]), int(r["count"])) for r in rows]

    async def get_user_rank(
        self, user_id: int, *, guild_id: int | None = None
    ) -> tuple[int | None, int]:
        """Return (1-based rank, total ranked smokers) for global or guild scope."""
        if guild_id is None:
            async with self.conn.execute(
                "SELECT COUNT(*) FROM users WHERE smoked_count > 0"
            ) as cursor:
                total_row = await cursor.fetchone()
            total_ranked = int(total_row[0]) if total_row else 0

            async with self.conn.execute(
                "SELECT smoked_count, updated_at FROM users WHERE user_id = ?",
                (user_id,),
            ) as cursor:
                target = await cursor.fetchone()

            if target is None or int(target["smoked_count"]) <= 0:
                return None, total_ranked

            async with self.conn.execute(
                """
                SELECT COUNT(*) + 1
                FROM users
                WHERE smoked_count > 0
                  AND (
                    smoked_count > ?
                    OR (smoked_count = ? AND updated_at < ?)
                    OR (smoked_count = ? AND updated_at = ? AND user_id < ?)
                  )
                """,
                (
                    target["smoked_count"],
                    target["smoked_count"],
                    target["updated_at"],
                    target["smoked_count"],
                    target["updated_at"],
                    user_id,
                ),
            ) as cursor:
                rank_row = await cursor.fetchone()
            return (int(rank_row[0]) if rank_row else None), total_ranked

        async with self.conn.execute(
            """
            SELECT COUNT(*)
            FROM users u
            JOIN user_guilds ug ON ug.user_id = u.user_id
            WHERE ug.guild_id = ? AND u.smoked_count > 0
            """,
            (guild_id,),
        ) as cursor:
            total_row = await cursor.fetchone()
        total_ranked = int(total_row[0]) if total_row else 0

        async with self.conn.execute(
            """
            SELECT u.smoked_count, u.updated_at
            FROM users u
            JOIN user_guilds ug ON ug.user_id = u.user_id
            WHERE ug.guild_id = ? AND u.user_id = ?
            """,
            (guild_id, user_id),
        ) as cursor:
            target = await cursor.fetchone()

        if target is None or int(target["smoked_count"]) <= 0:
            return None, total_ranked

        async with self.conn.execute(
            """
            SELECT COUNT(*) + 1
            FROM users u
            JOIN user_guilds ug ON ug.user_id = u.user_id
            WHERE ug.guild_id = ?
              AND u.smoked_count > 0
              AND (
                u.smoked_count > ?
                OR (u.smoked_count = ? AND u.updated_at < ?)
                OR (u.smoked_count = ? AND u.updated_at = ? AND u.user_id < ?)
              )
            """,
            (
                guild_id,
                target["smoked_count"],
                target["smoked_count"],
                target["updated_at"],
                target["smoked_count"],
                target["updated_at"],
                user_id,
            ),
        ) as cursor:
            rank_row = await cursor.fetchone()
        return (int(rank_row[0]) if rank_row else None), total_ranked

    async def get_leaderboard(
        self,
        *,
        limit: int = 10,
        offset: int = 0,
        guild_id: int | None = None,
    ) -> tuple[list[LeaderboardEntry], int]:
        """Fetch a page of ranked smokers plus total ranked user count."""
        if guild_id is None:
            async with self.conn.execute(
                "SELECT COUNT(*) FROM users WHERE smoked_count > 0"
            ) as cursor:
                total_row = await cursor.fetchone()
            total = int(total_row[0]) if total_row else 0

            async with self.conn.execute(
                """
                SELECT user_id, selected_pack, smoked_count, lifetime_smoked
                FROM users
                WHERE smoked_count > 0
                ORDER BY smoked_count DESC, updated_at ASC, user_id ASC
                LIMIT ? OFFSET ?
                """,
                (limit, offset),
            ) as cursor:
                rows = await cursor.fetchall()
        else:
            async with self.conn.execute(
                """
                SELECT COUNT(*)
                FROM users u
                JOIN user_guilds ug ON ug.user_id = u.user_id
                WHERE ug.guild_id = ? AND u.smoked_count > 0
                """,
                (guild_id,),
            ) as cursor:
                total_row = await cursor.fetchone()
            total = int(total_row[0]) if total_row else 0

            async with self.conn.execute(
                """
                SELECT u.user_id, u.selected_pack, u.smoked_count, u.lifetime_smoked
                FROM users u
                JOIN user_guilds ug ON ug.user_id = u.user_id
                WHERE ug.guild_id = ? AND u.smoked_count > 0
                ORDER BY u.smoked_count DESC, u.updated_at ASC, u.user_id ASC
                LIMIT ? OFFSET ?
                """,
                (guild_id, limit, offset),
            ) as cursor:
                rows = await cursor.fetchall()

        entries = [
            LeaderboardEntry(
                rank=offset + idx + 1,
                user_id=int(row["user_id"]),
                selected_pack=row["selected_pack"],
                smoked_count=int(row["smoked_count"]),
                lifetime_smoked=int(row["lifetime_smoked"]),
            )
            for idx, row in enumerate(rows)
        ]
        return entries, total

    async def record_command_usage(self, command_name: str) -> None:
        now_iso = format_utc_iso(utc_now())
        async with self._write_lock:
            await self.conn.execute(
                """
                INSERT INTO command_stats (command_name, usage_count, last_used_at)
                VALUES (?, 1, ?)
                ON CONFLICT(command_name) DO UPDATE SET
                    usage_count = command_stats.usage_count + 1,
                    last_used_at = excluded.last_used_at
                """,
                (command_name, now_iso),
            )
            await self.conn.commit()

    async def get_recent_users(self, *, limit: int = 10) -> list[UserProfile]:
        async with self.conn.execute(
            """
            SELECT user_id, selected_pack, smoked_count, lifetime_smoked,
                   reset_count, last_smoked_at, created_at, updated_at
            FROM users
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (limit,),
        ) as cursor:
            rows = await cursor.fetchall()
        return [_row_to_profile(row) for row in rows]

    async def get_top_smokers_raw(self, *, limit: int = 10) -> list[UserProfile]:
        async with self.conn.execute(
            """
            SELECT user_id, selected_pack, smoked_count, lifetime_smoked,
                   reset_count, last_smoked_at, created_at, updated_at
            FROM users
            ORDER BY smoked_count DESC, lifetime_smoked DESC, updated_at ASC
            LIMIT ?
            """,
            (limit,),
        ) as cursor:
            rows = await cursor.fetchall()
        return [_row_to_profile(row) for row in rows]

    async def get_pack_totals(self, *, limit: int = 15) -> list[PackTotal]:
        async with self.conn.execute(
            """
            SELECT pack_id,
                   COALESCE(SUM(count), 0) AS total_smoked,
                   COUNT(DISTINCT user_id) AS unique_smokers
            FROM pack_usage
            WHERE count > 0
            GROUP BY pack_id
            ORDER BY total_smoked DESC, unique_smokers DESC, pack_id ASC
            LIMIT ?
            """,
            (limit,),
        ) as cursor:
            rows = await cursor.fetchall()
        return [
            PackTotal(
                pack_id=str(row["pack_id"]),
                total_smoked=int(row["total_smoked"]),
                unique_smokers=int(row["unique_smokers"]),
            )
            for row in rows
        ]

    async def get_command_stats(self, *, limit: int = 20) -> list[CommandStat]:
        async with self.conn.execute(
            """
            SELECT command_name, usage_count, last_used_at
            FROM command_stats
            ORDER BY usage_count DESC, command_name ASC
            LIMIT ?
            """,
            (limit,),
        ) as cursor:
            rows = await cursor.fetchall()
        return [
            CommandStat(
                command_name=str(row["command_name"]),
                usage_count=int(row["usage_count"]),
                last_used_at=parse_utc_iso(row["last_used_at"]) or utc_now(),
            )
            for row in rows
        ]

    async def get_guild_user_counts(self) -> dict[int, int]:
        async with self.conn.execute(
            """
            SELECT guild_id, COUNT(*) AS user_count
            FROM user_guilds
            GROUP BY guild_id
            """
        ) as cursor:
            rows = await cursor.fetchall()
        return {int(row["guild_id"]): int(row["user_count"]) for row in rows}

    async def get_overview(self) -> DatabaseOverview:
        """Collect database health, row counts, user activity, and aggregates."""
        now = utc_now()
        cutoff_24h = format_utc_iso(now - timedelta(hours=24))
        cutoff_7d = format_utc_iso(now - timedelta(days=7))

        async with self.conn.execute("PRAGMA journal_mode;") as cursor:
            jm_row = await cursor.fetchone()
        journal_mode = str(jm_row[0]).upper() if jm_row else "UNKNOWN"

        async with self.conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM users) AS users_rows,
                (SELECT COUNT(*) FROM pack_usage) AS pack_usage_rows,
                (SELECT COUNT(*) FROM user_guilds) AS user_guilds_rows,
                (SELECT COUNT(*) FROM command_stats) AS command_stats_rows
            """
        ) as cursor:
            counts_row = await cursor.fetchone()
        assert counts_row is not None
        table_counts = TableCounts(
            users=int(counts_row["users_rows"]),
            pack_usage=int(counts_row["pack_usage_rows"]),
            user_guilds=int(counts_row["user_guilds_rows"]),
            command_stats=int(counts_row["command_stats_rows"]),
        )

        async with self.conn.execute(
            """
            SELECT
                COUNT(CASE WHEN smoked_count > 0 THEN 1 END) AS active_smokers,
                COUNT(CASE WHEN selected_pack IS NOT NULL THEN 1 END) AS users_with_pack,
                COUNT(CASE WHEN last_smoked_at >= ? THEN 1 END) AS active_24h,
                COUNT(CASE WHEN last_smoked_at >= ? THEN 1 END) AS active_7d,
                COALESCE(SUM(smoked_count), 0) AS total_current_smoked,
                COALESCE(SUM(lifetime_smoked), 0) AS total_lifetime_smoked,
                COALESCE(SUM(reset_count), 0) AS total_resets
            FROM users
            """,
            (cutoff_24h, cutoff_7d),
        ) as cursor:
            agg_row = await cursor.fetchone()
        assert agg_row is not None

        async with self.conn.execute(
            "SELECT COALESCE(SUM(usage_count), 0) FROM command_stats"
        ) as cursor:
            cmd_total_row = await cursor.fetchone()
        total_command_runs = int(cmd_total_row[0]) if cmd_total_row else 0

        top_packs = tuple(await self.get_pack_totals(limit=5))
        top_commands = tuple(await self.get_command_stats(limit=5))

        main_bytes = 0
        wal_bytes = 0
        shm_bytes = 0
        if self._db_path is not None:
            if self._db_path.exists():
                main_bytes = self._db_path.stat().st_size
            wal_path = Path(f"{self._db_path}-wal")
            shm_path = Path(f"{self._db_path}-shm")
            if wal_path.exists():
                wal_bytes = wal_path.stat().st_size
            if shm_path.exists():
                shm_bytes = shm_path.stat().st_size

        return DatabaseOverview(
            db_path=self._db_target,
            journal_mode=journal_mode,
            main_file_bytes=main_bytes,
            wal_file_bytes=wal_bytes,
            total_file_bytes=main_bytes + wal_bytes + shm_bytes,
            table_counts=table_counts,
            active_smokers=int(agg_row["active_smokers"]),
            users_with_pack=int(agg_row["users_with_pack"]),
            active_24h=int(agg_row["active_24h"]),
            active_7d=int(agg_row["active_7d"]),
            total_current_smoked=int(agg_row["total_current_smoked"]),
            total_lifetime_smoked=int(agg_row["total_lifetime_smoked"]),
            total_resets=int(agg_row["total_resets"]),
            total_command_runs=total_command_runs,
            top_packs=top_packs,
            top_commands=top_commands,
        )

    async def create_backup(self, destination: Path) -> Path:
        """Create a crash-safe snapshot of the live SQLite database."""
        destination.parent.mkdir(parents=True, exist_ok=True)
        async with self._write_lock:
            async with aiosqlite.connect(str(destination)) as backup_conn:
                await self.conn.backup(backup_conn)
        return destination
