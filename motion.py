"""
Varied movement biased toward goal — never steer into enemies on purpose.

Surrounded: thinnest-gap breakout, no random wander.
Open field: random legs, but each leg picks a clear-ish direction.
"""

from __future__ import annotations

import math
import random
from collections import deque
from typing import TYPE_CHECKING

from pathing import ang_of, from_ang, hypot, lane_clearance, norm, surrounded, thinnest_escape

if TYPE_CHECKING:
    from config_reload import HotConfig


class MotionState:
    def __init__(self) -> None:
        self.leg_mode = "SWEEP"
        self.leg_until = 0.0
        self.leg_dx = 1.0
        self.leg_dy = 0.0
        self.arc_sign = 1
        self.roam_x = 0.0
        self.roam_y = 0.0
        self.ring: deque[tuple[float, float, float]] = deque(maxlen=22)
        self.coin_key: tuple[int, int] | None = None

    def _coin_key(self, coin: dict) -> tuple[int, int]:
        return int(coin["x"] // 8), int(coin["y"] // 8)

    def _circling(self, px: float, py: float, now: float, cfg: HotConfig) -> bool:
        self.ring.append((px, py, now))
        if len(self.ring) < 10:
            return False
        oldest = self.ring[0]
        if now - oldest[2] > float(cfg["circle_window_s"]):
            return False
        net = hypot(px - oldest[0], py - oldest[1])
        path = 0.0
        prev = self.ring[0]
        for pt in list(self.ring)[1:]:
            path += hypot(pt[0] - prev[0], pt[1] - prev[1])
            prev = pt
        return net < float(cfg["circle_net_max"]) and path > float(cfg["circle_path_min"])

    def _pick_clear_leg(
        self,
        px: float,
        py: float,
        gx: float,
        gy: float,
        cfg: HotConfig,
        enemies: list[dict],
    ) -> tuple[float, float]:
        """Random leg that doesn't aim into the nearest enemy blob."""
        base = ang_of(gx, gy) if hypot(gx, gy) > 1e-6 else random.uniform(0, 2 * math.pi)
        spread = math.radians(float(cfg["leg_spread_deg"]))
        best_dx, best_dy = from_ang(base)
        best_score = -1e18
        for _ in range(10):
            ang = base + random.uniform(-spread, spread)
            dx, dy = from_ang(ang)
            clear = lane_clearance(px, py, dx, dy, cfg, enemies)
            align = dx * gx + dy * gy
            score = clear + align * 80.0
            if score > best_score:
                best_score = score
                best_dx, best_dy = dx, dy
        return best_dx, best_dy

    def _pick_roam_target(self, px: float, py: float, cfg: HotConfig, enemies: list[dict]) -> None:
        pad = 120.0
        best_x, best_y = float(cfg["arena_cx"]), float(cfg["arena_cy"])
        best_score = -1e18
        for _ in range(6):
            rx = random.uniform(float(cfg["arena_min_x"]) + pad, float(cfg["arena_max_x"]) - pad)
            ry = random.uniform(float(cfg["arena_min_y"]) + pad, float(cfg["arena_max_y"]) - pad)
            dx, dy = norm(rx - px, ry - py)
            score = lane_clearance(px, py, dx, dy, cfg, enemies, reach=500.0)
            if score > best_score:
                best_score = score
                best_x, best_y = rx, ry
        self.roam_x, self.roam_y = best_x, best_y

    def _new_leg(
        self,
        px: float,
        py: float,
        gx: float,
        gy: float,
        now: float,
        cfg: HotConfig,
        enemies: list[dict],
    ) -> None:
        self.leg_mode = random.choice(["SWEEP", "ARC", "CUT", "ROAM"])
        self.leg_until = now + random.uniform(float(cfg["leg_min_s"]), float(cfg["leg_max_s"]))
        self.arc_sign = random.choice([-1, 1])
        self.leg_dx, self.leg_dy = self._pick_clear_leg(px, py, gx, gy, cfg, enemies)
        if self.leg_mode == "ROAM":
            self._pick_roam_target(px, py, cfg, enemies)

    def apply(
        self,
        px: float,
        py: float,
        dx: float,
        dy: float,
        action: str,
        now: float,
        cfg: HotConfig,
        enemies: list[dict],
        *,
        coin: dict | None = None,
    ) -> tuple[float, float, str]:
        if action == "HOLD":
            return 0.0, 0.0, action

        # Tactics has already evaluated all escape lanes. Random legs or a
        # second surround blend can turn a safe dodge back into the horde.
        if action == "DODGE":
            gx, gy = norm(dx, dy)
            return gx, gy, action

        gx, gy = norm(dx, dy)
        if hypot(gx, gy) < 1e-6:
            gx, gy = norm(float(cfg["arena_cx"]) - px, float(cfg["arena_cy"]) - py)

        boxed = surrounded(px, py, enemies, cfg)

        # Surrounded or forced breakout — thinnest gap, no wander
        if boxed or action in ("TUNNEL", "BREAK"):
            ex, ey = thinnest_escape(px, py, enemies, cfg) if enemies else (gx, gy)
            blend = 0.7 if action in ("TUNNEL", "BREAK") else 0.55
            mx = ex * blend + gx * (1.0 - blend)
            my = ey * blend + gy * (1.0 - blend)
            return norm(mx, my)[0], norm(mx, my)[1], "OPEN"

        # Clear/detour paths from tactics — follow them, light wander only
        if action in ("CLEAR", "DETOUR", "AVOID", "COIN", "VACUUM", "GAP"):
            wander_w = float(cfg["wander_weight"]) * 0.25
            if coin is not None:
                cx, cy = coin["x"] - px, coin["y"] - py
                if hypot(cx, cy) < float(cfg["vacuum_r"]) * 1.6:
                    return gx, gy, action

            if coin is not None:
                key = self._coin_key(coin)
                if self.coin_key != key:
                    self.coin_key = key
                    self._new_leg(px, py, gx, gy, now, cfg, enemies)
                    self.ring.clear()

            if self._circling(px, py, now, cfg):
                self.ring.clear()
                return gx, gy, "BREAK"

            if now >= self.leg_until:
                self._new_leg(px, py, gx, gy, now, cfg, enemies)

            if self.leg_mode == "ARC":
                ang = ang_of(self.leg_dx, self.leg_dy) + float(cfg["arc_rate"]) * self.arc_sign
                self.leg_dx, self.leg_dy = from_ang(ang)

            lx, ly = self.leg_dx, self.leg_dy
            if self.leg_mode == "ROAM":
                rx, ry = norm(self.roam_x - px, self.roam_y - py)
                lx, ly = norm(lx * 0.4 + rx * 0.6, ly * 0.4 + ry * 0.6)

            wx = gx * (1.0 - wander_w) + lx * wander_w
            wy = gy * (1.0 - wander_w) + ly * wander_w
            return norm(wx, wy)[0], norm(wx, wy)[1], self.leg_mode

        # Dodge / escape / drift — goal already enemy-aware from tactics
        if coin is not None and now >= self.leg_until:
            self._new_leg(px, py, gx, gy, now, cfg, enemies)
        return gx, gy, action
