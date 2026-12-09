-- Margaret SQLite Schema
-- WAL mode and foreign_keys PRAGMAs are configured on connection startup.

CREATE TABLE IF NOT EXISTS users (
    user_id         INTEGER PRIMARY KEY,
    selected_pack   TEXT,
    smoked_count    INTEGER NOT NULL DEFAULT 0,
    lifetime_smoked INTEGER NOT NULL DEFAULT 0,
    reset_count     INTEGER NOT NULL DEFAULT 0,
    last_smoked_at  TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pack_usage (
    user_id INTEGER NOT NULL,
    pack_id TEXT NOT NULL,
    count   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, pack_id),
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS user_guilds (
    guild_id     INTEGER NOT NULL,
    user_id      INTEGER NOT NULL,
    last_seen_at TEXT NOT NULL,
    PRIMARY KEY (guild_id, user_id),
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS command_stats (
    command_name TEXT PRIMARY KEY,
    usage_count  INTEGER NOT NULL DEFAULT 0,
    last_used_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_users_leaderboard
    ON users (smoked_count DESC, updated_at ASC, user_id ASC);

CREATE INDEX IF NOT EXISTS idx_users_last_smoked
    ON users (last_smoked_at DESC);

CREATE INDEX IF NOT EXISTS idx_pack_usage_pack
    ON pack_usage (pack_id, count DESC);

CREATE INDEX IF NOT EXISTS idx_user_guilds_guild
    ON user_guilds (guild_id, user_id);
