from __future__ import annotations

import random
from datetime import datetime

import discord

from utils.packs import Pack

# Margaret visual palette
COLOR_EMBER = discord.Color.from_rgb(217, 119, 54)   # Warm cigarette ember / amber
COLOR_SMOKE = discord.Color.from_rgb(122, 130, 138)  # Muted smoke grey
COLOR_SUCCESS = discord.Color.from_rgb(76, 175, 125) # Confirmation green
COLOR_DANGER = discord.Color.from_rgb(224, 82, 82)   # Reset / warning red
COLOR_DEV = discord.Color.from_rgb(99, 102, 241)     # Developer panel indigo

CIGARETTES_PER_PACK = 20

_STYLE_LINES: dict[str, tuple[str, ...]] = {
    "menthol": (
        "You flick the lighter and take a cold pull off a **{pack}**.",
        "You light a **{pack}** and take a cool menthol drag.",
        "You tap out a **{pack}** and light up a menthol.",
    ),
    "unfiltered": (
        "You strike a match and take an unfiltered drag of **{pack}**.",
        "You light up a **{pack}**, straight tobacco with no filter.",
        "You tap a **{pack}** on the box, light it, and exhale a thick cloud.",
    ),
    "light": (
        "You light a **{pack}** and take a mild draw.",
        "You step out with a **{pack}** and take an easy drag.",
        "You light up a **{pack}** for a light smoke.",
    ),
    "charcoal": (
        "You light up a **{pack}** and take a smooth drag through the charcoal filter.",
        "You tap a **{pack}** out of the box and light it up.",
        "You flick your lighter and take a clean pull off a **{pack}**.",
    ),
    "default": (
        "You light a **{pack}** and take a slow drag.",
        "You tap one out of the box and light up a **{pack}**.",
        "You step outside and light up a **{pack}**.",
        "You spark a **{pack}** and take a quick smoke break.",
    ),
}


def pick_smoke_line(pack: Pack) -> str:
    """Choose a flavor line tailored to the pack's style."""
    style_lower = pack.style.lower()
    if "menthol" in style_lower:
        pool = _STYLE_LINES["menthol"]
    elif "unfiltered" in style_lower:
        pool = _STYLE_LINES["unfiltered"]
    elif "charcoal" in style_lower:
        pool = _STYLE_LINES["charcoal"]
    elif "light" in style_lower or "smooth" in style_lower:
        pool = _STYLE_LINES["light"]
    else:
        pool = _STYLE_LINES["default"]
    return random.choice(pool).format(pack=pack.name)


def format_packs_equivalent(count: int) -> str:
    """Format cigarette count as pack equivalent (20 cigarettes per pack)."""
    if count <= 0:
        return "0 packs"
    packs = count / CIGARETTES_PER_PACK
    if packs.is_integer():
        whole = int(packs)
        return f"{whole:,} {'pack' if whole == 1 else 'packs'}"
    return f"{packs:,.2f} packs"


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
