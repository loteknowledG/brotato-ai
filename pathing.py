"""Shared pathing — avoid enemies, break surrounds through thinnest gap."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from config_reload import HotConfig


def hypot(dx: float, dy: float) -> float:
    return math.hypot(dx, dy)


def norm(dx: float, dy: float) -> tuple[float, float]:
    d = hypot(dx, dy)
    if d < 1e-6:
        return 0.0, 0.0
    return dx / d, dy / d


def from_ang(a: float) -> tuple[float, float]:
    return math.cos(a), math.sin(a)


def ang_of(dx: float, dy: float) -> float:
    return math.atan2(dy, dx)


def surrounded(px: float, py: float, enemies: list[dict], cfg: HotConfig) -> bool:
    if not enemies:
        return False
    r = float(cfg["surround_r"])
    counts = [0, 0, 0, 0]
    close = 0
    for e in enemies:
        ex, ey = e["x"] - px, e["y"] - py
        d = hypot(ex, ey)
        if d > r:
            continue
        close += 1
        bucket = int((math.atan2(ey, ex) + math.pi) / (2 * math.pi) * 4) % 4
        counts[bucket] += 1
    filled = sum(1 for c in counts if c > 0)
    return filled >= int(cfg["surround_sectors"]) or close >= int(cfg["surround_min"])


def corridor_blockers(
    px: float,
    py: float,
    dx: float,
    dy: float,
    reach: float,
    cfg: HotConfig,
    enemies: list[dict],
) -> int:
    lane_half = float(cfg["tunnel_lane_r"])
    body_r = float(cfg["enemy_body_r"])
    count = 0
    for e in enemies:
        ex, ey = e["x"] - px, e["y"] - py
        proj = ex * dx + ey * dy
        if proj <= body_r or proj >= reach:
            continue
        if abs(ex * dy - ey * dx) > lane_half + body_r:
            continue
        count += 1
    return count


def lane_clearance(
    px: float,
    py: float,
    dx: float,
    dy: float,
    cfg: HotConfig,
    enemies: list[dict],
    reach: float = 320.0,
) -> float:
    """Higher = fewer enemies blocking this direction."""
    score = float("inf")
    avoid_r = float(cfg["avoid_enemy_r"])
    for e in enemies:
        ex, ey = e["x"] - px, e["y"] - py
        d = hypot(ex, ey)
        if d > avoid_r:
            continue
        proj = ex * dx + ey * dy
        if proj <= 0:
            continue
        perp = abs(ex * dy - ey * dx)
        lane = perp * 0.75 + max(0.0, 100.0 - proj) * 0.25
        score = min(score, lane)
    return score if score < float("inf") else avoid_r


def thinnest_escape(px: float, py: float, enemies: list[dict], cfg: HotConfig) -> tuple[float, float]:
    """Surrounded — run toward the thinnest wall."""
    scans = max(12, int(cfg["open_scan"]))
    r = float(cfg["surround_r"])
    body_r = float(cfg["enemy_body_r"])
    best_ang = 0.0
    best_score = -1e18
    for i in range(scans):
        ang = (2 * math.pi * i) / scans
        dx, dy = from_ang(ang)
        depth = 0
        min_perp = float("inf")
        for e in enemies:
            ex, ey = e["x"] - px, e["y"] - py
            if hypot(ex, ey) > r * 1.4:
                continue
            proj = ex * dx + ey * dy
            if proj <= body_r:
                continue
            perp = abs(ex * dy - ey * dx)
            min_perp = min(min_perp, perp)
            if perp < float(cfg["tunnel_lane_r"]) + body_r:
                depth += 1
        score = min_perp * 2.5 - depth * 180.0
        if score > best_score:
            best_score = score
            best_ang = ang
    return from_ang(best_ang)


def safest_toward(
    px: float,
    py: float,
    tx: float,
    ty: float,
    enemies: list[dict],
    cfg: HotConfig,
    *,
    allow_barge: bool,
) -> tuple[float, float, str]:
    """
    Pick direction toward (tx, ty) that avoids enemies when possible.
    Barge through thinnest gap only when allow_barge (surrounded).
    """
    gx, gy = tx - px, ty - py
    reach = hypot(gx, gy)
    if reach < 1e-3:
        return 0.0, 0.0, "HOLD"
    if not enemies:
        return norm(gx, gy)[0], norm(gx, gy)[1], "CLEAR"

    direct = ang_of(gx, gy)
    spread = math.radians(float(cfg["tunnel_spread_deg"]))
    samples = max(11, int(cfg["tunnel_samples"]))
    min_align = float(cfg["tunnel_min_align"])

    best_clear = None
    best_clear_align = -1.0
    best_any = None
    best_any_score = -1e18

    for i in range(samples):
        t = i / max(samples - 1, 1)
        ang = direct + spread * (2.0 * t - 1.0)
        dx, dy = from_ang(ang)
        align = dx * (gx / reach) + dy * (gy / reach)
        if align < min_align * 0.5:
            continue
        blockers = corridor_blockers(px, py, dx, dy, reach, cfg, enemies)
        clearance = lane_clearance(px, py, dx, dy, cfg, enemies, reach)
        score = clearance + align * 120.0 - blockers * 2500.0 - abs(ang - direct) * 30.0

        if blockers == 0 and align >= min_align and align > best_clear_align:
            best_clear_align = align
            best_clear = (dx, dy, align)

        if score > best_any_score:
            best_any_score = score
            best_any = (dx, dy, blockers, clearance, align)

    if best_clear is not None:
        return best_clear[0], best_clear[1], "CLEAR"

    if best_any is not None and best_any[2] == 0:
        return best_any[0], best_any[1], "DETOUR"

    if allow_barge:
        ex, ey = thinnest_escape(px, py, enemies, cfg)
        blend = 0.55
        dx = ex * blend + (gx / reach) * (1.0 - blend)
        dy = ey * blend + (gy / reach) * (1.0 - blend)
        return norm(dx, dy)[0], norm(dx, dy)[1], "BREAK"

    if best_any is not None:
        return best_any[0], best_any[1], "AVOID"

    return norm(gx, gy)[0], norm(gx, gy)[1], "COIN"
