# Margaret 🚬

A lightweight Discord bot built with Python and `discord.py`, inspired by Sora's vape feature - reimagined around cigarettes. Backed by SQLite (`aiosqlite`).

---

## Features

### Cigarette Commands (`/cigarettes`)
Works in servers, DMs, and group DMs — both when added to a server and when installed directly to a user's Discord profile.

- **`/cigarettes smoke`** - Lights up your currently chosen cigarette (+1, globally tracked, 7.5s cooldown).
- **`/cigarettes pick [pack]`** - Pick or switch your active cigarette pack.
- **`/cigarettes packs`** - Browse the curated list of cigarette packs.
- **`/cigarettes smoked [user]`** - View how many cigarettes you (or another user) has smoked, pack equivalents, global rank, favorite pack, and last-smoked time.
- **`/cigarettes leaderboard [scope]`** - `Global` by default, or filtered to `This Server`.
- **`/cigarettes reset`** - Reset your cigarettes smoked count to `0`.

### Developer Commands (`/dev`)
Restricted to Discord application owners and any user IDs listed in `DEV_USER_IDS`. All responses are ephemeral and restricted to server installs (never exposed to user-profile installs). If `DEV_GUILD_ID` is set in `.env`, `/dev` commands register **only** in that server.

- **`/dev overview`** - Discord guild/member reach, registered DB user counts, active smokers (total / 24h / 7d), SQLite disk size & WAL status, exact row counts per table, cigarette aggregates, top packs, and top commands.
- **`/dev process`** - Gateway WebSocket ping, REST API round-trip ping, SQLite query ping, process RAM (RSS / VMS / %), host RAM, process/host CPU %, threads, active `asyncio` tasks, open FDs, uptime, Python/`discord.py` versions, and Git SHA.
- **`/dev db [view] [user] [limit]`** - Read-only database browser (`recent_users`, `top_smokers`, `pack_totals`, `command_stats`, or a single `user` with their full per-pack breakdown).
- **`/dev guilds`** - Paginated list of connected servers with member counts and Margaret users seen.
- **`/dev reload [target]`** - Hot-reload `data/packs.json` (or packs + cogs).
- **`/dev sync [scope]`** - Manually sync slash commands (`auto`, `dev_guild`, or `global`).
- **`/dev backup`** - Creates a SQLite snapshot and sends it as a `.db` file attachment.

---

## Setup

### 1. Prerequisites
- Python **3.12+**
- A Discord bot application from the [Discord Developer Portal](https://discord.com/developers/applications)
  - No privileged intents are required.
  - Under **Installation → Installation Contexts**, enable **Guild Install** (`bot` + `applications.commands`) and **User Install** (`applications.commands`) so users can add Margaret to servers or directly to their Discord profile.
  - After enabling **User Install**, sync global commands (`/dev sync scope:global` or restart with `SYNC_COMMANDS_ON_STARTUP=true`).

### 2. Install Dependencies
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```
Or with `pyproject.toml` (including test dependencies):
```bash
pip install -e ".[dev]"
```

### 3. Configure `.env`
```bash
cp .env.example .env
```

- `DISCORD_TOKEN` *(required)*
- `DEV_USER_IDS` *(optional)* - Comma-separated Discord user IDs allowed to run `/dev` commands (the bot's application owner is automatically allowed).
- `DEV_GUILD_ID` *(optional)* - Private server ID where `/dev` commands should appear exclusively. Leave blank to register `/dev` globally.
- `SMOKE_COOLDOWN_SECONDS` *(default: `7.5`)*
- `SYNC_COMMANDS_ON_STARTUP` *(default: `true`)* - Once synced in production, set to `false` and run `/dev sync` when commands change.

### 4. Run Margaret
```bash
python bot.py
```

---

## Curating Cigarette Packs

All available packs live in [`data/packs.json`](data/packs.json). Each entry follows this format:

```json
{
  "id": "marlboro_red",
  "name": "Marlboro Red",
  "origin": "🇺🇸 USA",
  "style": "Full Flavor",
  "tagline": "Bold, unmistakable classic full-bodied tobacco."
}
```

After editing `data/packs.json`, run `/dev reload` to apply changes. If a pack is removed later, users who had it selected will automatically be prompted to choose a new one.

---

## Running Tests

```bash
pytest
```
