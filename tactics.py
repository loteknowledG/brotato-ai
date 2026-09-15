"""Loot + combat goal picking — avoid enemies, detour when clear path exists."""

from __future__ import annotations

import math

from config_reload import HotConfig
from pathing import safest_toward, surrounded
from tunnel_loot import find_loot_tunnel


def hypot(dx: float, dy: float) -> float:
    return math.hypot(dx, dy)


def norm(dx: float, dy: float) -> tuple[float, float]:
    d = hypot(dx, dy)
    if d < 1e-6:
        return 0.0, 0.0
    return dx / d, dy / d


def nearest(px: float, py: float, points: list[dict]) -> tuple[dict, float] | None:
    best: dict | None = None
    best_d = float("inf")
    for p in points:
        d = hypot(p["x"] - px, p["y"] - py)
        if d < best_d:
            best_d = d
            best = p
    return (best, best_d) if best is not None else None


def center_pull(px: float, py: float, cfg: HotConfig) -> tuple[float, float]:
    return norm(float(cfg["arena_cx"]) - px, float(cfg["arena_cy"]) - py)


def in_corner(px: float, py: float, cfg: HotConfig) -> bool:
    m = float(cfg["corner_margin"])
    return (
        px < float(cfg["arena_min_x"]) + m
        or px > float(cfg["arena_max_x"]) - m
        or py < float(cfg["arena_min_y"]) + m
        or py > float(cfg["arena_max_y"]) - m
    )


def corner_escape(px: float, py: float, cfg: HotConfig) -> tuple[float, float]:
    cx, cy = center_pull(px, py, cfg)
    margin = float(cfg["corner_margin"])
    dx, dy = cx * 2.0, cy * 2.0
    if px < float(cfg["arena_min_x"]) + margin:
        dx += 2.0
    if px > float(cfg["arena_max_x"]) - margin:
        dx -= 2.0
    if py < float(cfg["arena_min_y"]) + margin:
        dy += 2.0
    if py > float(cfg["arena_max_y"]) - margin:
        dy -= 2.0
    return norm(dx, dy)


def decide_raw(
    px: float,
    py: float,
    enemies: list[dict],
    loot: list[dict],
    cfg: HotConfig,
) -> tuple[float, float, str, dict | None, dict | None]:
    hold_r = float(cfg["loot_hold_r"])
    danger_r = float(cfg["danger_r"])

    enemy_hit = nearest(px, py, enemies)
    nearest_enemy = enemy_hit[0] if enemy_hit else None
    enemy_d = enemy_hit[1] if enemy_hit else float("inf")
    coin: dict | None = None
    boxed = surrounded(px, py, enemies, cfg)

    # Survival takes precedence over loot, including coins under our feet.
    if nearest_enemy is not None and (enemy_d < max(danger_r, 110.0) or boxed):
        away_x, away_y = norm(px - nearest_enemy["x"], py - nearest_enemy["y"])
        dx, dy = safe_escape(px, py, away_x, away_y, enemies, cfg)
        return dx, dy, "DODGE", nearest_enemy, None

    if loot:
        coin_hit = nearest(px, py, loot)
        if coin_hit is not None:
            coin, dist = coin_hit
            if dist <= hold_r:
                return 0.0, 0.0, "HOLD", nearest_enemy, coin
            if enemies:
                plan = find_loot_tunnel(px, py, coin, enemies, cfg)
                dx, dy, label = plan.dx, plan.dy, plan.mode
            else:
                dx, dy = norm(coin["x"] - px, coin["y"] - py)
                label = "COIN"
            if dist <= float(cfg["vacuum_r"]) and label not in ("TUNNEL", "BREAK"):
                label = "VACUUM"
            return dx, dy, label, nearest_enemy, coin

    if in_corner(px, py, cfg):
        if enemies:
            dx, dy, label = safest_toward(
                px,
                py,
                float(cfg["arena_cx"]),
                float(cfg["arena_cy"]),
                enemies,
                cfg,
                allow_barge=boxed,
            )
            return dx, dy, "ESCAPE" if label == "CLEAR" else label, nearest_enemy, None
        dx, dy = corner_escape(px, py, cfg)
        return dx, dy, "ESCAPE", nearest_enemy, None

    if nearest_enemy is not None and enemy_d < danger_r:
        dx, dy = norm(px - nearest_enemy["x"], py - nearest_enemy["y"])
        return dx, dy, "DODGE", nearest_enemy, None

    if enemies:
        dx, dy, label = safest_toward(
            px,
            py,
            float(cfg["arena_cx"]),
            float(cfg["arena_cy"]),
            enemies,
            cfg,
            allow_barge=boxed,
        )
        return dx, dy, label if label != "CLEAR" else "DRIFT", nearest_enemy, None

    dx, dy = center_pull(px, py, cfg)
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        dx, dy = 1.0, 0.0
    return dx, dy, "DRIFT", nearest_enemy, None


def safe_escape(px, py, gx, gy, enemies, cfg):
    """Score full-circle escape segments, not just distance from one enemy.

    Uses static positions: projectile/velocity prediction needs richer telemetry.
    Walls are hard limits unless already outside the configured arena.
    """
    reach = 100.0
    nearby = [e for e in enemies if hypot(e["x"]-px, e["y"]-py) < 380]
    best = (-float("inf"), 0.0, 0.0)
    for i in range(32):
        angle = i * math.tau / 32
        dx, dy = math.cos(angle), math.sin(angle)
        tx, ty = px + dx*reach, py + dy*reach
        wall = min(tx-float(cfg["arena_min_x"]), float(cfg["arena_max_x"])-tx,
                   ty-float(cfg["arena_min_y"]), float(cfg["arena_max_y"])-ty)
        clearance = 380.0
        endpoint = 380.0
        for e in nearby:
            ex, ey = e["x"]-px, e["y"]-py
            along = max(0.0, min(reach, ex*dx+ey*dy))
            clearance = min(clearance, hypot(ex-dx*along, ey-dy*along))
            endpoint = min(endpoint, hypot(e["x"]-tx, e["y"]-ty))
        score = clearance*4 + endpoint + (gx*dx+gy*dy)*12
        score -= max(0.0, 45-wall)*4
        if wall < 0:
            score -= 10000 + abs(wall)*100
        if score > best[0]:
            best = score, dx, dy
    return best[1], best[2]
