from __future__ import annotations

from datetime import datetime

import discord

# Margaret visual palette
COLOR_EMBER = discord.Color.from_rgb(217, 119, 54)   # Warm cigarette ember / amber
COLOR_SMOKE = discord.Color.from_rgb(122, 130, 138)  # Muted smoke grey
COLOR_SUCCESS = discord.Color.from_rgb(76, 175, 125) # Confirmation green
COLOR_DANGER = discord.Color.from_rgb(224, 82, 82)   # Reset / warning red
COLOR_DEV = discord.Color.from_rgb(99, 102, 241)     # Developer panel indigo

CIGARETTES_PER_PACK = 20


def format_packs_equivalent(count: int) -> str:
    """Format cigarette count as pack equivalent (20 cigarettes per pack)."""
    if count <= 0:
        return "0 packs"
    packs = count / CIGARETTES_PER_PACK
    if packs.is_integer():
        whole = int(packs)
        return f"{whole:,} {'pack' if whole == 1 else 'packs'}"
    return f"{packs:,.2f} packs"


def format_ordinal(n: int) -> str:
    """Format an integer as an English ordinal (e.g. '1st', '2nd', '3rd', '11th', '1,001st')."""
    abs_n = abs(n)
    if 11 <= (abs_n % 100) <= 13:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(abs_n % 10, "th")
    return f"{n:,}{suffix}"


def rank_badge(rank: int) -> str:
    if rank == 1:
        return "🥇"
    if rank == 2:
        return "🥈"
    if rank == 3:
        return "🥉"
    return f"`#{rank}`"


def format_duration(seconds: float) -> str:
    """Format elapsed seconds into a compact human-readable duration."""
    total = max(0, int(seconds))
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)

    parts: list[str] = []
    if days:
        parts.append(f"{days}d")
    if hours or parts:
        parts.append(f"{hours}h")
    if minutes or parts:
        parts.append(f"{minutes}m")
    parts.append(f"{secs}s")
    return " ".join(parts)


def format_bytes(num_bytes: int) -> str:
    """Format byte counts into KB/MB/GB strings."""
    if num_bytes < 1024:
        return f"{num_bytes} B"
    value = float(num_bytes)
    for unit in ("KB", "MB", "GB", "TB"):
        value /= 1024.0
        if value < 1024.0 or unit == "TB":
            return f"{value:.2f} {unit}"
    return f"{num_bytes} B"


def discord_timestamp(dt: datetime | None, *, style: str = "R") -> str:
    """Format a UTC datetime into Discord's dynamic timestamp syntax."""
    if dt is None:
        return "Never"
    return f"<t:{int(dt.timestamp())}:{style}>"
