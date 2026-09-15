"""
Find a path to loot — clear lanes first, barge only when surrounded.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from pathing import corridor_blockers, hypot, norm, safest_toward, surrounded

if TYPE_CHECKING:
    from config_reload import HotConfig


@dataclass(frozen=True)
class TunnelPlan:
    dx: float
    dy: float
    mode: str
    blockers: int
    wall_depth: int


def find_loot_tunnel(
    px: float,
    py: float,
    coin: dict,
    enemies: list[dict],
    cfg: HotConfig,
) -> TunnelPlan:
    boxed = surrounded(px, py, enemies, cfg)
    dx, dy, mode = safest_toward(
        px, py, coin["x"], coin["y"], enemies, cfg, allow_barge=boxed
    )
    reach = hypot(coin["x"] - px, coin["y"] - py)
    blockers = corridor_blockers(px, py, dx, dy, reach, cfg, enemies) if enemies else 0
    depth = 1 if blockers > 0 else 0
    if mode == "BREAK":
        mode = "TUNNEL"
    return TunnelPlan(dx=dx, dy=dy, mode=mode, blockers=blockers, wall_depth=depth)
