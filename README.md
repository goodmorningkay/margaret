# Margaret 🚬

A lightweight Discord bot built with Python and `discord.py`, inspired by Sora's vape feature — reimagined around cigarettes. Backed by SQLite (`aiosqlite`) with global user tracking, an easily editable cigarette pack catalog, and a private developer diagnostics suite.

---

## Features

### Cigarette Commands (`/cigarettes`)
- **`/cigarettes smoke`** — Lights up your currently chosen cigarette (+1, globally tracked, 7.5s cooldown). If you haven't picked a pack yet, prompts you with an interactive dropdown and a one-click button to light up immediately.
- **`/cigarettes pick [pack]`** — Pick or switch your active cigarette pack via slash autocomplete or an interactive dropdown menu (keeps your existing smoked count).
- **`/cigarettes packs`** — Browse the curated list of cigarette packs with origin, style, description, and your currently selected pack highlighted.
- **`/cigarettes smoked [user]`** — View how many cigarettes you (or another user) has smoked, pack equivalents, global rank, favorite pack, and last-smoked time.
- **`/cigarettes leaderboard [scope]`** — Paginated leaderboard of smokers (`Global` by default, or filtered to `This Server`).
- **`/cigarettes reset`** — Reset your lungs (sets your current cigarettes smoked count back to `0`) with a confirmation dialog.

### Developer Commands (`/dev`)
Restricted to Discord application owners and any user IDs listed in `DEV_USER_IDS`. All responses are ephemeral. If `DEV_GUILD_ID` is set in `.env`, `/dev` commands register **only** in that server so public servers never see them.

- **`/dev overview`** — Discord guild/member reach, registered DB user counts, active smokers (total / 24h / 7d), SQLite disk size & WAL status, exact row counts per table, cigarette aggregates, top packs, and top commands.
- **`/dev process`** — Dedicated process overview: Gateway WebSocket ping, REST API round-trip ping, SQLite query ping, process RAM (RSS / VMS / %), host RAM, process/host CPU %, threads, active `asyncio` tasks, open FDs, uptime, Python/`discord.py` versions, and Git SHA.
- **`/dev db [view] [user] [limit]`** — Read-only database browser (`recent_users`, `top_smokers`, `pack_totals`, `command_stats`, or a single `user` with their full per-pack breakdown).
- **`/dev guilds`** — Paginated list of connected servers with member counts and Margaret users seen.
- **`/dev reload [target]`** — Hot-reload `data/packs.json` (or packs + cogs) without restarting the bot.
- **`/dev sync [scope]`** — Manually sync slash commands (`auto`, `dev_guild`, or `global`).
- **`/dev backup`** — Creates a crash-safe online SQLite snapshot and sends it privately as a `.db` file attachment.

---

## Setup

### 1. Prerequisites
- Python **3.12+**
- A Discord bot application from the [Discord Developer Portal](https://discord.com/developers/applications)
  - No privileged intents are required (`Intents.default()` is sufficient).
  - Invite the bot with the `bot` and `applications.commands` OAuth2 scopes.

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
Copy the template and fill in your bot token:
```bash
cp .env.example .env
```

Key settings in `.env`:
- `DISCORD_TOKEN` *(required)* — Bot token from the Discord Developer Portal.
- `DEV_USER_IDS` *(optional)* — Comma-separated Discord user IDs allowed to run `/dev` commands (the bot's application owner is automatically allowed).
- `DEV_GUILD_ID` *(optional)* — Private server ID where `/dev` commands should appear exclusively. Leave blank to register `/dev` globally (still owner-locked).
- `SMOKE_COOLDOWN_SECONDS` *(default: `7.5`)* — Cooldown in seconds between `/cigarettes smoke` uses.
- `SYNC_COMMANDS_ON_STARTUP` *(default: `true`)* — Auto-sync slash commands on boot. Once synced in production, you can set this to `false` and run `/dev sync` when commands change.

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

After editing `data/packs.json`, run `/dev reload` in Discord to apply changes live without restarting Margaret. If a pack is removed later, users who had it selected will automatically be prompted to choose a new one while keeping their smoked count.

---

## Running Tests

```bash
pytest
```
