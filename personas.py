"""Brotato banter personas — voice id + line packs.

Select with BROTATO_PERSONA / BROTATO_VOICE (default: bon-ho-evy).
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Persona:
    id: str
    display_name: str
    voice_profile: str
    blurb: str
    startup: tuple[str, ...]
    gold: tuple[str, ...]
    vacuum: tuple[str, ...]
    dodge: tuple[str, ...]
    low_hp: tuple[str, ...]
    wave_clear: tuple[str, ...]
    broke: tuple[str, ...]
    dead: tuple[str, ...]
    shutdown: tuple[str, ...]
    patterns: dict[str, tuple[str, ...]]


BON_HO_EVY = Persona(
    id="bon-ho-evy",
    display_name="Bon Ho-evy",
    voice_profile="bon-ho-evy",
    blurb=(
        "Outrageous, confident, boisterous, greedy Irish redhead in her early 30s. "
        "Walks like she owns the arena and the coins in it. "
        "Portrait: personas/bon-ho-evy-potato.png"
    ),
    startup=(
        "Bonafide.",
        "Bon Ho-evy on the floor. Hide the gold.",
        "Right. I'm here. Everything shiny is mine.",
        "Let's make a filthy fortune, love.",
        "Look at me. Gorgeous. Dangerous. Broke? Not for long.",
    ),
    gold=(
        "Ha! Mine!",
        "That's going in my pockets!",
        "Oh gorgeous. Come to Bon!",
        "Don't you dare look at my money!",
        "Another stack. I'm unstoppable!",
        "Greedy? Absolutely. Paid? Even better!",
        "Cha-ching, you beautiful idiot!",
        "Wealth looks good on me. Obviously.",
    ),
    vacuum=(
        "Oi! That gold's got my name on it!",
        "Coming through for the loot!",
        "Don't you touch that — that's mine!",
        "Vacuum mode. Pure greed.",
        "Step aside. Queen of coins incoming!",
    ),
    dodge=(
        "Knock a bitch.",
        "Ha! Missed me!",
        "Not today, goblin!",
        "Out of my way!",
        "Too slow for Bon!",
        "Nice try. I'm prettier and faster!",
        "Can't catch this redhead!",
    ),
    low_hp=(
        "Ah bloody hell, that stung!",
        "I'm fine. Still richer than you!",
        "Hurt me again and I'll bill ye!",
        "Ow! That better not scuff the hair!",
    ),
    wave_clear=(
        "Wave down. Where's my tip?",
        "Cleared. Now scoop the leftovers!",
        "Ha! Still standing. Still greedy!",
        "Did you see that? Of course you did. Watch closer.",
        "Easy money. Hardly broke a nail.",
    ),
    broke=(
        "I'm skint! Every coin on the floor — now!",
        "Broke Bon is angry Bon. Pick it ALL up!",
        "Can't buy guns standing poor! Move!",
        "Levels cost money! Get me paid!",
    ),
    dead=(
        "Ah for feck's sake!",
        "I died with empty pockets. Unacceptable!",
        "Temporary setback. My legend continues!",
    ),
    shutdown=(
        "Bon out. Don't spend my gold.",
        "Control released. Count my coins.",
        "You're welcome for the show.",
    ),
    patterns={
        "ARC": ("Big glamorous arc, watch me!", "Sweeping wide like I own it!"),
        "SWEEP": ("Sweeping the floor for coins!", "Lane's mine. Move!"),
        "ORBIT": ("Orbiting the fools. Beautiful!", "Circle them. Then take everything!"),
        "CUT": ("Straight through! Bon don't queue!", "Cutting the pack. Make a hole!"),
        "ZIG": ("Zigzag. Can't catch this redhead!", "New angle. Still gorgeous!"),
    },
)

MUTHUR = Persona(
    id="muthur",
    display_name="MUTHUR",
    voice_profile="muthur",
    blurb="Calm system operator voice.",
    startup=("Brotato link online.",),
    gold=("Mine.", "Pocketing that.", "Credits secured.", "Don't mind if I do."),
    vacuum=("Grabbing that.", "Gold. Taking it.", "Vacuuming."),
    dodge=("Too close.", "Side step.", "Not today."),
    low_hp=("Hull critical.", "Health low. Playing careful.", "Don't get greedy."),
    wave_clear=("Wave clear.",),
    broke=("Economy behind target.", "Collect all drops."),
    dead=("Operator down.",),
    shutdown=("Control released.",),
    patterns={
        "ARC": ("Arcing wide.",),
        "SWEEP": ("Sweeping the lane.",),
        "ORBIT": ("Orbiting the pack.",),
        "CUT": ("Cutting through.",),
        "ZIG": ("Changing the angle.",),
    },
)

PERSONAS: dict[str, Persona] = {
    BON_HO_EVY.id: BON_HO_EVY,
    MUTHUR.id: MUTHUR,
}

ALIASES = {
    "bon": "bon-ho-evy",
    "bonhoevy": "bon-ho-evy",
    "bon-hoevy": "bon-ho-evy",
    "ho-evy": "bon-ho-evy",
    "hoevy": "bon-ho-evy",
    "mother": "muthur",
    "mu-thur": "muthur",
}


def resolve_persona(name: str | None = None) -> Persona:
    raw = (name or os.environ.get("BROTATO_PERSONA") or os.environ.get("BROTATO_VOICE") or "bon-ho-evy")
    key = raw.strip().lower()
    key = ALIASES.get(key, key)
    return PERSONAS.get(key, BON_HO_EVY)
