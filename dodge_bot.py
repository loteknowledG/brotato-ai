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


def center_pull(px: float, py: float, cfg: HotConfig) -> tuple[float, float]:
    r = hypot(px, py)
    soft = float(cfg["arena_soft"])
    hard = float(cfg["arena_hard"])
    if r < soft:
        return 0.0, 0.0
    ix, iy = norm(-px, -py)
    t = 1.0 if r >= hard else (r - soft) / max(hard - soft, 1.0)
    w = 0.6 + 1.6 * t
    return ix * w, iy * w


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
        self.patterns = ["ARC", "SWEEP", "ORBIT", "CUT", "ZIG"]
        self.pattern_i = 0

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

    def decide(
        self,
        px: float,
        py: float,
        enemies: list[dict],
        loot: list[dict],
        buddy: tuple[float, float] | None = None,
    ) -> tuple[float, float, str, dict | None]:
        now = time.time()
        pickup_r = float(self.cfg["pickup_r"]) * float(self.cfg["greed"])
        loot_lock_r = float(self.cfg["loot_lock_r"]) * float(self.cfg["greed"])
        danger_r = float(self.cfg["danger_r"])
        soft_enemy_r = float(self.cfg["loot_soft_enemy_r"])
        block_r = float(self.cfg["loot_enemy_block_r"])

        hit = nearest(px, py, enemies)
        nearest_enemy = hit[0] if hit else None
        min_d = hit[1] if hit else float("inf")

        # --- 1) Vacuum: never walk past nearby money ---
        close_loot = [p for p in loot if hypot(p["x"] - px, p["y"] - py) <= pickup_r]
        if close_loot:
            t, _ = nearest(px, py, close_loot)  # type: ignore[misc]
            assert t is not None
            self.loot_target = (t["x"], t["y"])
            dx, dy = norm(t["x"] - px, t["y"] - py)
            # Only micro-dodge if something is literally on top of you
            if nearest_enemy is not None and min_d < danger_r:
                ax, ay = norm(px - nearest_enemy["x"], py - nearest_enemy["y"])
                dx += ax * 0.55
                dy += ay * 0.55
            mx, my, label = self._apply_heading(dx, dy, "VACUUM")
            return mx, my, label, nearest_enemy

        # --- 2) Sticky mid-range loot lock (one pile, not flickering) ---
        if self.loot_target is not None:
            tx, ty = self.loot_target
            # Drop lock if we passed it / it vanished
            still = any(hypot(p["x"] - tx, p["y"] - ty) < 40.0 for p in loot)
            dist = hypot(tx - px, ty - py)
            if (not still) or dist < 25.0 or dist > loot_lock_r + 80:
                self.loot_target = None
            else:
                dx, dy = norm(tx - px, ty - py)
                if nearest_enemy is not None and min_d < soft_enemy_r:
                    ax, ay = norm(px - nearest_enemy["x"], py - nearest_enemy["y"])
                    dx += ax * 0.4
                    dy += ay * 0.4
                cx, cy = center_pull(px, py, self.cfg)
                mx, my, label = self._apply_heading(dx + cx * 0.25, dy + cy * 0.25, "LOOT")
                return mx, my, label, nearest_enemy

        if self.loot_target is None and loot:
            # Lock the closest reachable pile (prefer nearer than shinier far)
            cand = nearest(px, py, loot)
            if cand is not None and cand[1] <= loot_lock_r:
                # Don't lock if an enemy sits almost on top of it and we're soft
                blocked = False
                if enemies:
                    for e in enemies:
                        if (
                            hypot(e["x"] - cand[0]["x"], e["y"] - cand[0]["y"]) < block_r
                            and min_d < 90
                        ):
                            blocked = True
                            break
                if not blocked:
                    self.loot_target = (cand[0]["x"], cand[0]["y"])
                    dx, dy = norm(cand[0]["x"] - px, cand[0]["y"] - py)
                    mx, my, label = self._apply_heading(dx, dy, "LOOT")
                    return mx, my, label, nearest_enemy

        # --- 3) Pattern travel (varied, committed) ---
        if nearest_enemy is not None and min_d < danger_r:
            # Side-step, keep forward momentum — do not reverse heading
            ax, ay = norm(px - nearest_enemy["x"], py - nearest_enemy["y"])
            fx, fy = from_ang(self.heading)
            # Prefer continuing forward + lateral dodge
            dx = fx * 0.9 + ax * 0.7
            dy = fy * 0.9 + ay * 0.7
            # Nudge pattern refresh after panic so we don't resume a dead end
            if now >= self.pattern_until - 0.2:
                self._start_pattern(now, "CUT")
            mx, my, label = self._apply_heading(dx, dy, "DODGE")
            return mx, my, label, nearest_enemy

        dx, dy, label = self._desired_from_pattern(px, py, enemies, now)
        buddy_pull = float(self.cfg["buddy_pull"])
        if buddy is not None and buddy_pull > 0:
            bx, by = norm(buddy[0] - px, buddy[1] - py)
            dx += bx * buddy_pull
            dy += by * buddy_pull
        mx, my, label = self._apply_heading(dx, dy, label)
        return mx, my, label, nearest_enemy

    def _apply_heading(self, dx: float, dy: float, label: str) -> tuple[float, float, str]:
        if abs(dx) < 1e-6 and abs(dy) < 1e-6:
            dx, dy = from_ang(self.heading)
        want = ang_of(dx, dy)
        self.heading = lerp_angle(self.heading, want, float(self.cfg["max_turn"]))
        mx, my = from_ang(self.heading)
        return mx, my, label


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

    try:
        while True:
            cfg.poll()
            player = read_player()
            if player is None:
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

            stats = get("/api/stats")
            gold = None
            if stats and stats.get("success"):
                gold = stats["data"].get("gold")
                if last_gold is not None and gold is not None and gold > last_gold:
                    gained = gold - last_gold
                    print(f"  +gold {gained} (total {gold})")
                    # Likely picked something — clear loot lock so we retarget
                    brain.loot_target = None
                    if gained >= 2 or random.random() < 0.45:
                        voice.say(random.choice(persona.gold), priority=1)
                last_gold = gold

            mx, my, action, nearest_enemy = brain.decide(px, py, enemies, loot)

            # Voice hooks — never block movement
            if action == "VACUUM" and last_action != "VACUUM":
                voice.say(random.choice(persona.vacuum), priority=2)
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
            if nearest_enemy is not None:
                post("/api/aim", {"x": nearest_enemy["x"], "y": nearest_enemy["y"]})

            dist = (
                hypot(nearest_enemy["x"] - px, nearest_enemy["y"] - py)
                if nearest_enemy
                else -1
            )
            g = f" gold={gold}" if gold is not None else ""
            hp_s = f"{hp:.0f}/{max_hp:.0f}" if hp >= 0 else "?"
            print(
                f"[{persona.display_name}] HP {hp_s}{g} | e={len(enemies)} loot={len(loot)} | "
                f"{action}/{brain.pattern} d={dist:.0f} pos=({px:.0f},{py:.0f})"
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
