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
CIGARETTES_PER_CARTON = 200

_STYLE_LINES: dict[str, tuple[str, ...]] = {
    "menthol": (
        "You flick the lighter and take an icy, crisp pull off a **{pack}**.",
        "Cool menthol smoke curls into the air from your **{pack}**.",
        "You light up a **{pack}** — sharp, cold, and unmistakably menthol.",
    ),
    "unfiltered": (
        "You strike a match and take a heavy, unfiltered drag of **{pack}**.",
        "No filter, straight tobacco — you light up a **{pack}**.",
        "You tap down a **{pack}**, spark it up, and exhale a thick cloud.",
    ),
    "light": (
        "You light a **{pack}** and take a smooth, mellow draw.",
        "Easygoing and clean — you puff away on a **{pack}**.",
        "You spark up a **{pack}** and watch a thin ribbon of smoke drift upward.",
    ),
    "charcoal": (
        "You light up a **{pack}** — velvety, rich draw through the charcoal filter.",
        "A smooth Japanese cloud rises as you light a **{pack}**.",
        "You spark a **{pack}** and enjoy a crisp, full-bodied pull.",
    ),
    "default": (
        "You spark up a **{pack}** and take a slow, steady drag.",
        "You tap one out of the box and light up a **{pack}**.",
        "A warm ember glows at the tip of your **{pack}**.",
        "You step out for a quick smoke with a **{pack}**.",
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


def milestone_note(smoked_count: int) -> str | None:
    """Return a short milestone callout for notable counts, if any."""
    if smoked_count == 1:
        return "First cigarette lit — welcome to the ashtray."
    if smoked_count == 69:
        return "Nice."
    if smoked_count == 100:
        return "Milestone: 100 cigarettes smoked (5 full packs)!"
    if smoked_count == 420:
        return "420 cigarettes down. Impressive commitment."
    if smoked_count == 1000:
        return "Milestone: 1,000 cigarettes smoked (5 full cartons)!"
    if smoked_count % CIGARETTES_PER_CARTON == 0:
        cartons = smoked_count // CIGARETTES_PER_CARTON
        plural = "carton" if cartons == 1 else "cartons"
        return f"That's **{cartons} {plural}** smoked ({smoked_count:,} cigarettes)."
    if smoked_count % CIGARETTES_PER_PACK == 0:
        packs = smoked_count // CIGARETTES_PER_PACK
        plural = "pack" if packs == 1 else "packs"
        return f"Empty box! That's **{packs} full {plural}** down."
    return None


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
