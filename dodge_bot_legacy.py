"""
Brotato bot — varied pathing + vacuum nearby gold.

Fixes dumb back-and-forth:
  - sticky heading with limited turn rate (no 180 flips)
  - multi-second pattern commitments (arc / sweep / orbit / cut)
  - nearby loot always wins; lock one coin until grabbed
"""

from __future__ import annotations

import math
import random
import time
from collections import deque

import requests

from config_reload import HotConfig
from personas import resolve_persona
from voice_banter import Narrator

BASE = "http://localhost:8082"


def get(path: str) -> dict | None:
    try:
        return requests.get(BASE + path, timeout=2).json()
    except requests.RequestException:
        return None


def post(path: str, data: dict | None = None) -> dict | None:
    try:
        return requests.post(BASE + path, json=data or {}, timeout=2).json()
    except requests.RequestException:
        return None


def hypot(dx: float, dy: float) -> float:
    return math.hypot(dx, dy)


def norm(dx: float, dy: float) -> tuple[float, float]:
    d = hypot(dx, dy)
    if d < 1e-6:
        return 0.0, 0.0
    return dx / d, dy / d


def ang_of(dx: float, dy: float) -> float:
    return math.atan2(dy, dx)


def from_ang(a: float) -> tuple[float, float]:
    return math.cos(a), math.sin(a)


def lerp_angle(a: float, b: float, max_step: float) -> float:
    d = (b - a + math.pi) % (2 * math.pi) - math.pi
    if abs(d) <= max_step:
        return a + d
    return a + math.copysign(max_step, d)


def nearest(px: float, py: float, points: list[dict]) -> tuple[dict, float] | None:
    best = None
    best_d = float("inf")
    for p in points:
        d = hypot(p["x"] - px, p["y"] - py)
        if d < best_d:
            best_d = d
            best = p
    return (best, best_d) if best is not None else None


def loot_neighbors(p: dict, loot: list[dict], radius: float) -> int:
    return sum(
        1
        for q in loot
        if q is not p and hypot(q["x"] - p["x"], q["y"] - p["y"]) <= radius
    )


def enemy_on_pile(p: dict, enemies: list[dict], block_r: float) -> bool:
    return any(hypot(e["x"] - p["x"], e["y"] - p["y"]) < block_r for e in enemies)


def cluster_center(p: dict, loot: list[dict], radius: float) -> tuple[float, float]:
    pts = [q for q in loot if hypot(q["x"] - p["x"], q["y"] - p["y"]) <= radius]
    if len(pts) <= 1:
        return float(p["x"]), float(p["y"])
    sx = sum(q["x"] for q in pts)
    sy = sum(q["y"] for q in pts)
    n = float(len(pts))
    return sx / n, sy / n


def best_loot(
    px: float,
    py: float,
    loot: list[dict],
    enemies: list[dict],
    cfg: HotConfig,
    max_dist: float,
) -> tuple[dict, float] | None:
    """Score piles by distance, cluster density, and enemy blockage."""
    if not loot:
        return None
    near_r = float(cfg["loot_near_r"])
    in_range = [p for p in loot if hypot(p["x"] - px, p["y"] - py) <= max_dist]
    if not in_range:
        return None
    # Kills mean nothing without the pickup — nearest drop wins when close
    near_hit = nearest(px, py, in_range)
    if near_hit and near_hit[1] <= near_r:
        return near_hit

    block_r = float(cfg["loot_enemy_block_r"])
    cluster_r = float(cfg["loot_cluster_r"])
    greed = float(cfg["greed"])
    best: dict | None = None
    best_score = -1e18
    for p in in_range:
        d = hypot(p["x"] - px, p["y"] - py)
        if enemy_on_pile(p, enemies, block_r):
            continue
        cluster = loot_neighbors(p, loot, cluster_r)
        enemy_pen = 0.0
        for e in enemies:
            ed = hypot(e["x"] - p["x"], e["y"] - p["y"])
            if ed < float(cfg["loot_soft_enemy_r"]):
                enemy_pen += (float(cfg["loot_soft_enemy_r"]) - ed) * 0.8
        score = (cluster * 90.0 + 140.0) * greed - d * 1.65 - enemy_pen * 0.04
        if score > best_score:
            best_score = score
            best = p
    if best is None:
        return near_hit
    return best, hypot(best["x"] - px, best["y"] - py)


def center_pull(px: float, py: float, cfg: HotConfig) -> tuple[float, float]:
    cx = float(cfg["arena_cx"])
    cy = float(cfg["arena_cy"])
    dx, dy = cx - px, cy - py
    r = hypot(dx, dy)
    soft = float(cfg["arena_soft"])
    hard = float(cfg["arena_hard"])
    if r < soft:
        return 0.0, 0.0
    ux, uy = dx / r, dy / r
    t = 1.0 if r >= hard else (r - soft) / max(hard - soft, 1.0)
    w = 0.6 + 1.8 * t
    return ux * w, uy * w


def corner_escape(px: float, py: float, cfg: HotConfig) -> tuple[float, float]:
    margin = float(cfg["corner_margin"])
    min_x = float(cfg["arena_min_x"])
    max_x = float(cfg["arena_max_x"])
    min_y = float(cfg["arena_min_y"])
    max_y = float(cfg["arena_max_y"])
    cx = float(cfg["arena_cx"])
    cy = float(cfg["arena_cy"])
    dx, dy = 0.0, 0.0
    if px < min_x + margin:
        dx += (min_x + margin - px) / margin * 2.5
    if px > max_x - margin:
        dx -= (px - (max_x - margin)) / margin * 2.5
    if py < min_y + margin:
        dy += (min_y + margin - py) / margin * 2.5
    if py > max_y - margin:
        dy -= (py - (max_y - margin)) / margin * 2.5
    if abs(dx) > 1e-3 or abs(dy) > 1e-3:
        tx, ty = norm(cx - px, cy - py)
        dx += tx * 1.4
        dy += ty * 1.4
    return dx, dy


def in_corner(px: float, py: float, cfg: HotConfig) -> bool:
    m = float(cfg["corner_margin"]) * 0.7
    return (
        px < float(cfg["arena_min_x"]) + m
        or px > float(cfg["arena_max_x"]) - m
        or py < float(cfg["arena_min_y"]) + m
        or py > float(cfg["arena_max_y"]) - m
    )


def widest_gap(px: float, py: float, enemies: list[dict], n: int = 16) -> tuple[float, float]:
    """Dash toward the direction with the most open space."""
    if not enemies:
        return from_ang(random.uniform(0, 2 * math.pi))
    best_ang = 0.0
    best_score = -1e18
    for i in range(n):
        ang = (2 * math.pi * i) / n
        dx, dy = from_ang(ang)
        score = float("inf")
        for e in enemies:
            ex, ey = e["x"] - px, e["y"] - py
            proj = ex * dx + ey * dy
            if proj <= 0:
                continue
            perp = abs(ex * dy - ey * dx)
            lane = perp * 0.65 + max(0.0, 120.0 - proj) * 0.35
            score = min(score, lane)
        if score > best_score:
            best_score = score
            best_ang = ang
    return from_ang(best_ang)


def enemy_centroid(enemies: list[dict]) -> tuple[float, float] | None:
    if not enemies:
        return None
    sx = sum(e["x"] for e in enemies)
    sy = sum(e["y"] for e in enemies)
    n = float(len(enemies))
    return sx / n, sy / n


def wait_for_server() -> None:
    print("Waiting for http://localhost:8082 ...")
    while True:
        r = get("/")
        if r and r.get("status") == "ok":
            print("Server online.")
            return
        time.sleep(1)


class Brain:
    def __init__(self, cfg: HotConfig) -> None:
        self.cfg = cfg
        self.heading = 0.0
        self.pattern = "SWEEP"
        self.pattern_until = 0.0
        self.orbit_sign = 1.0
        self.sweep_ang = 0.0
        self.loot_target: tuple[float, float] | None = None
        self.loot_stuck_since: float = 0.0
        self.loot_stuck_gold: float | None = None
        self.last_enemy_count = 0
        self.last_loot_count = 0
        self.payday_until = 0.0
        self.patterns = ["ARC", "SWEEP", "CUT", "ZIG"]  # no ORBIT — that was the trick
        self.pattern_i = 0
        self.pos_ring: deque[tuple[float, float, float]] = deque(maxlen=24)
        self.breakout_until = 0.0
        self.breakout_dir: tuple[float, float] = (1.0, 0.0)
        self.dodge_sign = 1.0

    def _kite_vector(
        self, px: float, py: float, enemy: dict, strength: float
    ) -> tuple[float, float]:
        """Flee + sticky lateral — avoids 180° ping-pong between two threats."""
        ax, ay = norm(px - enemy["x"], py - enemy["y"])
        lx, ly = -ay * self.dodge_sign, ax * self.dodge_sign
        return ax * strength + lx * (strength * 0.5), ay * strength + ly * (strength * 0.5)

    def _stuck_in_trick(self, px: float, py: float, now: float) -> bool:
        """Ping-pong / orbit loop: lots of movement, almost nowhere new."""
        self.pos_ring.append((px, py, now))
        if len(self.pos_ring) < 12:
            return False
        oldest = self.pos_ring[0]
        if now - oldest[2] > 2.2:
            return False
        net = hypot(px - oldest[0], py - oldest[1])
        path = 0.0
        prev = self.pos_ring[0]
        for pt in list(self.pos_ring)[1:]:
            path += hypot(pt[0] - prev[0], pt[1] - prev[1])
            prev = pt
        return net < 70.0 and path > 200.0

    def _start_breakout(
        self, px: float, py: float, enemies: list[dict], loot: list[dict], now: float
    ) -> None:
        loot_hit = best_loot(px, py, loot, enemies, self.cfg, float("inf")) if loot else None
        if loot_hit is not None:
            dx, dy = norm(loot_hit[0]["x"] - px, loot_hit[0]["y"] - py)
        else:
            dx, dy = widest_gap(px, py, enemies)
        cx, cy = center_pull(px, py, self.cfg)
        dx += cx * 0.4
        dy += cy * 0.4
        self.breakout_dir = norm(dx, dy)
        self.breakout_until = now + float(self.cfg["breakout_s"])
        self.loot_target = None
        self.heading = ang_of(*self.breakout_dir)
        self._start_pattern(now, "CUT")

    def _start_pattern(self, now: float, name: str | None = None) -> None:
        if name is None:
            self.pattern_i = (self.pattern_i + 1) % len(self.patterns)
            name = self.patterns[self.pattern_i]
        self.pattern = name
        self.pattern_until = now + random.uniform(
            float(self.cfg["pattern_min"]), float(self.cfg["pattern_max"])
        )
        if name == "ORBIT":
            self.orbit_sign = 1.0 if random.random() < 0.5 else -1.0
        if name in ("SWEEP", "ZIG", "CUT", "ARC"):
            # Fresh absolute heading — not a reverse of the last one
            base = self.heading + random.uniform(0.7, 2.2) * (
                1.0 if random.random() < 0.5 else -1.0
            )
            self.sweep_ang = base
            if name == "CUT":
                self.heading = base  # commit hard

    def _desired_from_pattern(
        self, px: float, py: float, enemies: list[dict], now: float
    ) -> tuple[float, float, str]:
        if now >= self.pattern_until:
            self._start_pattern(now)

        cx, cy = center_pull(px, py, self.cfg)
        cent = enemy_centroid(enemies)
        orbit_inner = float(self.cfg["orbit_inner"])
        orbit_outer = float(self.cfg["orbit_outer"])

        if self.pattern == "ORBIT" and cent is not None:
            # Circle the pack — one consistent CW/CCW for the whole commitment
            tx, ty = cent[0] - px, cent[1] - py
            d = hypot(tx, ty)
            if d < 1e-3:
                dx, dy = from_ang(self.heading)
            else:
                ux, uy = tx / d, ty / d
                # tangent
                dx = -uy * self.orbit_sign
                dy = ux * self.orbit_sign
                if d < orbit_inner:
                    dx -= ux * 0.8
                    dy -= uy * 0.8
                elif d > orbit_outer:
                    dx += ux * 0.5
                    dy += uy * 0.5
            dx += cx * 0.35
            dy += cy * 0.35
            return dx, dy, "ORBIT"

        if self.pattern == "ARC":
            # Curving path: rotate heading slowly in one direction
            self.sweep_ang += 0.22 * self.orbit_sign
            dx, dy = from_ang(self.sweep_ang)
            dx += cx * 0.4
            dy += cy * 0.4
            return dx, dy, "ARC"

        if self.pattern == "ZIG":
            # Long legs with occasional 60-degree cut, never 180
            phase = int((self.pattern_until - now) * 3) % 2
            ang = self.sweep_ang + (0.0 if phase == 0 else 1.05 * self.orbit_sign)
            dx, dy = from_ang(ang)
            dx += cx * 0.3
            dy += cy * 0.3
            return dx, dy, "ZIG"

        if self.pattern == "CUT":
            dx, dy = from_ang(self.sweep_ang)
            # Bias cut away from enemy mass
            if cent is not None:
                ax, ay = norm(px - cent[0], py - cent[1])
                # Blend but keep the committed cut dominant
                dx = dx * 0.75 + ax * 0.25
                dy = dy * 0.75 + ay * 0.25
            dx += cx * 0.5
            dy += cy * 0.5
            return dx, dy, "CUT"

        # SWEEP — straight-ish traverse across open ground
        dx, dy = from_ang(self.sweep_ang)
        dx += cx * 0.45
        dy += cy * 0.45
        return dx, dy, "SWEEP"

    def _nearest_loot(self, px: float, py: float, loot: list[dict]) -> tuple[dict, float] | None:
        return nearest(px, py, loot)

    def _rush_coin(
        self,
        px: float,
        py: float,
        loot: list[dict],
        nearest_enemy: dict | None,
        label: str,
    ) -> tuple[float, float, str, dict | None] | None:
        hit = self._nearest_loot(px, py, loot)
        if hit is None:
            return None
        coin, dist = hit
        self.loot_target = (coin["x"], coin["y"])
        hold_r = float(self.cfg["loot_hold_r"])
        vacuum_r = float(self.cfg["vacuum_r"])
        if dist <= hold_r:
            return 0.0, 0.0, "HOLD", nearest_enemy
        dx, dy = norm(coin["x"] - px, coin["y"] - py)
        self.heading = ang_of(dx, dy)
        if dist <= vacuum_r:
            return dx * 0.5, dy * 0.5, label, nearest_enemy
        return dx, dy, label, nearest_enemy

    def _note_payday(self, enemies: list[dict], loot: list[dict], now: float) -> None:
        ec = len(enemies)
        lc = len(loot)
        payday_s = float(self.cfg["payday_s"])
        if loot and ec < self.last_enemy_count:
            self.payday_until = max(self.payday_until, now + payday_s)
        if loot and lc > self.last_loot_count:
            self.payday_until = max(self.payday_until, now + payday_s * 0.85)
        self.last_enemy_count = ec
        self.last_loot_count = lc

    def _economy_behind(self, gold: float | None, wave: int) -> bool:
        if gold is None or wave <= 0:
            return False
        floor = wave * float(self.cfg["broke_gold_per_wave"])
        return gold < floor

    def _drive_loot(
        self,
        px: float,
        py: float,
        enemies: list[dict],
        loot: list[dict],
        nearest_enemy: dict | None,
        min_d: float,
        pickup_r: float,
        loot_lock_r: float,
        loot_sweep: bool,
        gold: float | None,
        now: float,
    ) -> tuple[float, float, str, dict | None] | None:
        vacuum_r = float(self.cfg["vacuum_r"])
        grab_r = float(self.cfg["loot_grab_r"])

        near_hit = self._nearest_loot(px, py, loot)
        near_d = near_hit[1] if near_hit else float("inf")
        hold_r = float(self.cfg["loot_hold_r"])

        if near_hit is not None and near_d <= hold_r:
            return 0.0, 0.0, "HOLD", nearest_enemy

        # Stuck on coins: visible loot nearby but gold flat — snap to nearest coin
        if gold is not None and near_d < 220.0:
            if self.loot_stuck_gold != gold:
                self.loot_stuck_gold = gold
                self.loot_stuck_since = now
            elif now - self.loot_stuck_since > 0.55:
                if near_hit is not None:
                    coin = near_hit[0]
                    self.loot_target = (coin["x"], coin["y"])
                    dx, dy = norm(coin["x"] - px, coin["y"] - py)
                    self.heading = ang_of(dx, dy)
                    return dx, dy, "GRAB", nearest_enemy
        else:
            self.loot_stuck_gold = gold
            self.loot_stuck_since = now

        mult = 2.8 if loot_sweep else 1.25
        if len(loot) >= 3:
            mult *= 1.15
        cand = best_loot(px, py, loot, enemies, self.cfg, loot_lock_r * mult)
        if cand is None and near_hit is not None:
            cand = near_hit
        if cand is None:
            return None

        tx, ty = cand[0]["x"], cand[0]["y"]
        dist = cand[1]

        # Stick to one coin until grabbed — release when we walk through it
        if self.loot_target is not None:
            lx, ly = self.loot_target
            lock_d = hypot(lx - px, ly - py)
            if lock_d <= grab_r:
                self.loot_target = None
            elif lock_d < dist * 0.95:
                tx, ty = lx
                dist = lock_d
        if self.loot_target is None:
            self.loot_target = (tx, ty)

        dx, dy = norm(tx - px, ty - py)
        on_coin = dist <= vacuum_r

        # Weapons kill; feet collect. Don't sidestep away from fresh drops.
        if not on_coin and in_corner(px, py, self.cfg):
            wx, wy = corner_escape(px, py, self.cfg)
            dx += wx * 0.15
            dy += wy * 0.15
            dx, dy = norm(dx, dy)

        label = "VACUUM" if on_coin else "LOOT"
        direct = on_coin or dist <= pickup_r * 0.35
        mx, my, label = self._apply_heading(dx, dy, label, direct=direct)
        return mx, my, label, nearest_enemy

    def decide(
        self,
        px: float,
        py: float,
        enemies: list[dict],
        loot: list[dict],
        gold: float | None = None,
        wave: int = 0,
        buddy: tuple[float, float] | None = None,
    ) -> tuple[float, float, str, dict | None]:
        now = time.time()
        pickup_r = float(self.cfg["pickup_r"]) * float(self.cfg["greed"])
        loot_lock_r = float(self.cfg["loot_lock_r"]) * float(self.cfg["greed"])
        danger_r = float(self.cfg["danger_r"])
        soft_enemy_r = float(self.cfg["loot_soft_enemy_r"])

        hit = nearest(px, py, enemies)
        nearest_enemy = hit[0] if hit else None
        min_d = hit[1] if hit else float("inf")

        sweep_r = float(self.cfg["loot_sweep_enemy_r"])
        loot_sweep = not enemies or min_d >= sweep_r

        self._note_payday(enemies, loot, now)
        broke = self._economy_behind(gold, wave)
        if broke and loot:
            self.payday_until = max(self.payday_until, now + float(self.cfg["payday_s"]) * 1.5)

        # --- 0) Wave over — vacuum the floor before shop (no guns if we leave coins) ---
        if loot and not enemies:
            rush = self._rush_coin(px, py, loot, nearest_enemy, "CLEANUP")
            if rush is not None:
                return rush

        # --- 1) Broke for this wave — payday until we're funded again ---
        if loot and broke:
            rush = self._rush_coin(px, py, loot, nearest_enemy, "BROKE")
            if rush is not None:
                return rush

        # --- 2) Fresh drops — payday rush (kills = 0 gold until pickup) ---
        if loot and now < self.payday_until:
            rush = self._rush_coin(px, py, loot, nearest_enemy, "PAYDAY")
            if rush is not None:
                return rush

        # --- 3) Coins on screen — beeline, grab hard ---
        if loot:
            out = self._drive_loot(
                px,
                py,
                enemies,
                loot,
                nearest_enemy,
                min_d,
                pickup_r,
                loot_lock_r,
                loot_sweep,
                gold,
                now,
            )
            if out is not None:
                return out
            rush = self._rush_coin(px, py, loot, nearest_enemy, "GRAB")
            if rush is not None:
                return rush

        # --- 4) Corner escape (no coins visible) ---
        if in_corner(px, py, self.cfg):
            wx, wy = corner_escape(px, py, self.cfg)
            if enemies:
                gx, gy = widest_gap(px, py, enemies)
                dx = wx * 1.5 + gx * 0.45
                dy = wy * 1.5 + gy * 0.45
            else:
                dx, dy = wx, wy
            self.loot_target = None
            self.breakout_until = now + float(self.cfg["breakout_s"])
            self.breakout_dir = norm(dx, dy)
            mx, my, label = self._apply_heading(dx, dy, "ESCAPE", direct=True)
            return mx, my, label, nearest_enemy

        # --- 5) Break ping-pong / orbit trick ---
        if now < self.breakout_until:
            dx, dy = self.breakout_dir
            if loot:
                hit = best_loot(px, py, loot, enemies, self.cfg, loot_lock_r)
                if hit is not None:
                    lx, ly = norm(hit[0]["x"] - px, hit[0]["y"] - py)
                    dx = dx * 0.3 + lx * 0.7
                    dy = dy * 0.3 + ly * 0.7
            mx, my, label = self._apply_heading(dx, dy, "BREAKOUT", direct=True)
            return mx, my, label, nearest_enemy
        if self._stuck_in_trick(px, py, now) and not loot:
            self._start_breakout(px, py, enemies, loot, now)
            dx, dy = self.breakout_dir
            mx, my, label = self._apply_heading(dx, dy, "BREAKOUT", direct=True)
            return mx, my, label, nearest_enemy

        # --- 6) Combat movement (no coins visible) ---
        if nearest_enemy is not None and min_d < danger_r:
            ax, ay = norm(px - nearest_enemy["x"], py - nearest_enemy["y"])
            perp_x, perp_y = -ay * self.dodge_sign, ax * self.dodge_sign
            fx, fy = from_ang(self.heading)
            dx = fx * 0.55 + ax * 0.75 + perp_x * 0.45
            dy = fy * 0.55 + ay * 0.75 + perp_y * 0.45
            dx, dy = self._blend_walls(dx, dy, px, py)
            if now >= self.pattern_until - 0.2:
                self._start_pattern(now, "CUT")
            mx, my, label = self._apply_heading(dx, dy, "DODGE", direct=False)
            return mx, my, label, nearest_enemy

        dx, dy, label = self._desired_from_pattern(px, py, enemies, now)
        dx, dy = self._blend_walls(dx, dy, px, py)
        if loot:
            bias = best_loot(px, py, loot, enemies, self.cfg, loot_lock_r * 0.85)
            if bias is not None:
                lx, ly = norm(bias[0]["x"] - px, bias[0]["y"] - py)
                w = float(self.cfg["loot_path_bias"]) * float(self.cfg["greed"])
                dx += lx * w
                dy += ly * w
                label = "LOOT+" + label
        buddy_pull = float(self.cfg["buddy_pull"])
        if buddy is not None and buddy_pull > 0:
            bx, by = norm(buddy[0] - px, buddy[1] - py)
            dx += bx * buddy_pull
            dy += by * buddy_pull
        mx, my, label = self._apply_heading(dx, dy, label)
        return mx, my, label, nearest_enemy

    def _blend_walls(self, dx: float, dy: float, px: float, py: float) -> tuple[float, float]:
        cx, cy = center_pull(px, py, self.cfg)
        wx, wy = corner_escape(px, py, self.cfg)
        return dx + cx * 0.35 + wx * 0.9, dy + cy * 0.35 + wy * 0.9

    def _apply_heading(
        self, dx: float, dy: float, label: str, *, direct: bool = False
    ) -> tuple[float, float, str]:
        if abs(dx) < 1e-6 and abs(dy) < 1e-6:
            dx, dy = from_ang(self.heading)
        want = ang_of(dx, dy)
        turn = float(self.cfg["max_turn_loot"] if direct else self.cfg["max_turn"])
        self.heading = lerp_angle(self.heading, want, turn)
        mx, my = from_ang(self.heading)
        return mx, my, label


def should_drive(enemies: list[dict], loot: list[dict]) -> bool:
    """Only drive during combat — release in shop, menus, item pick."""
    if enemies:
        return True
    return bool(loot)


def read_player() -> tuple[float, float, float, float, bool] | None:
    pos = get("/api/player_pos")
    if pos and pos.get("success"):
        d = pos["data"]
        return float(d["x"]), float(d["y"]), float(d["health"]), float(d.get("max_health", d["health"])), bool(d.get("dead"))
    # Fallback: entities scan
    ents = get("/api/entities")
    if ents and ents.get("success"):
        for e in ents.get("entities", []):
            if e.get("type") == "player":
                return float(e["x"]), float(e["y"]), -1.0, -1.0, False
    return None


def main() -> None:
    wait_for_server()
    cfg = HotConfig()
    persona = resolve_persona()
    print(f"Pattern+vacuum bot running as {persona.display_name} - Ctrl+C to stop.\n")
    print(f"  {persona.blurb}\n")
    print(f"  Hot-reload: edit heuristic_config.json between rounds (no restart).\n")
    brain = Brain(cfg)
    brain._start_pattern(time.time(), "SWEEP")
    voice = Narrator(profile=persona.voice_profile)
    voice.say(random.choice(persona.startup), priority=5, force=True)

    last_gold = None
    last_pattern = brain.pattern
    last_action = ""
    had_enemies = False
    low_hp_said = False
    driving = False

    try:
        while True:
            cfg.poll()
            player = read_player()
            if player is None:
                if driving:
                    post("/api/release")
                    driving = False
                    print("[idle] menus — control released.")
                time.sleep(0.35)
                continue
            px, py, hp, max_hp, dead = player
            if dead:
                voice.say(random.choice(persona.dead), priority=10, force=True)
                print("Player dead - stopping.")
                break

            enemies_resp = get("/api/enemies")
            enemies = (
                enemies_resp.get("enemies", [])
                if enemies_resp and enemies_resp.get("success")
                else []
            )

            ents = get("/api/entities")
            loot: list[dict] = []
            if ents and ents.get("success"):
                for e in ents.get("entities", []):
                    if e.get("type") == "other":
                        loot.append(e)

            if not should_drive(enemies, loot):
                if driving:
                    post("/api/release")
                    driving = False
                    print("[idle] shop/menu — your controller is yours.")
                time.sleep(0.2)
                continue

            stats = get("/api/stats")
            wave_resp = get("/api/wave")
            wave = 0
            if wave_resp and wave_resp.get("success"):
                wave = int(wave_resp.get("current_wave") or 0)

            gold = None
            if stats and stats.get("success"):
                gold = stats["data"].get("gold")
                if last_gold is not None and gold is not None and gold > last_gold:
                    gained = gold - last_gold
                    print(f"  +gold {gained} (total {gold})")
                    # Likely picked something — clear loot lock so we retarget
                    brain.loot_target = None
                    brain.loot_stuck_since = time.time()
                    brain.loot_stuck_gold = gold
                    if gained >= 2 or random.random() < 0.45:
                        voice.say(random.choice(persona.gold), priority=1)
                last_gold = gold

            mx, my, action, nearest_enemy = brain.decide(
                px, py, enemies, loot, gold=gold, wave=wave
            )

            # Voice hooks — never block movement
            if action == "VACUUM" and last_action != "VACUUM":
                voice.say(random.choice(persona.vacuum), priority=2)
            elif action in ("PAYDAY", "CLEANUP") and last_action != action:
                voice.say(random.choice(persona.vacuum), priority=2)
            elif action == "BROKE" and last_action != "BROKE":
                voice.say(random.choice(persona.broke), priority=3, force=True)
            elif action == "DODGE" and last_action != "DODGE":
                voice.say(random.choice(persona.dodge), priority=4)
            elif brain.pattern != last_pattern:
                lines = persona.patterns.get(brain.pattern)
                if lines and random.random() < 0.55:
                    voice.say(random.choice(lines), priority=0)
                last_pattern = brain.pattern

            if hp >= 0 and max_hp > 0:
                if hp / max_hp <= 0.35:
                    if not low_hp_said:
                        voice.say(random.choice(persona.low_hp), priority=6)
                        low_hp_said = True
                else:
                    low_hp_said = False

            if enemies:
                had_enemies = True
            elif had_enemies and len(enemies) == 0:
                voice.say(random.choice(persona.wave_clear), priority=3)
                had_enemies = False

            last_action = action

            post("/api/move", {"x": mx, "y": my})
            driving = True
            if nearest_enemy is not None:
                post("/api/aim", {"x": nearest_enemy["x"], "y": nearest_enemy["y"]})

            dist = (
                hypot(nearest_enemy["x"] - px, nearest_enemy["y"] - py)
                if nearest_enemy
                else -1
            )
            loot_d = -1.0
            near_loot = nearest(px, py, loot) if loot else None
            if near_loot:
                loot_d = near_loot[1]
            g = f" gold={gold}" if gold is not None else ""
            hp_s = f"{hp:.0f}/{max_hp:.0f}" if hp >= 0 else "?"
            econ = ""
            if gold is not None and wave > 0:
                target = wave * float(cfg["broke_gold_per_wave"])
                econ = " BROKE" if gold < target else " OK"
            print(
                f"[{persona.display_name}] w={wave} HP {hp_s}{g}{econ} | e={len(enemies)} loot={len(loot)} | "
                f"{action}/{brain.pattern} ed={dist:.0f} ld={loot_d:.0f} pos=({px:.0f},{py:.0f})"
            )
            time.sleep(float(cfg["tick_s"]))
    except KeyboardInterrupt:
        print("\nInterrupted.")
    finally:
        post("/api/release")
        voice.shutdown(random.choice(persona.shutdown))
        print("Control released.")


if __name__ == "__main__":
    main()
