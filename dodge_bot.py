"""
Bon Ho-evy bot runner.

Instant hot-reload (~60ms after save):
  tactics.py, motion.py, tunnel_loot.py, config_reload.py, heuristic_config.json

Restart dodge_bot.py only if you change this file or voice/personas.
"""

from __future__ import annotations

import argparse
import math
import os
import random
import time

import requests

import motion
import tactics
from build_plan import BuildPlan, choose_action
from code_reload import CodeReloader
from config_reload import HotConfig
from personas import resolve_persona
from voice_banter import Narrator
from learning import Learner

BASE = os.environ.get("BROTATO_API_URL", "http://localhost:8082").rstrip("/")
PLAYER_INDEX: int | None = None


def get(path: str) -> dict | None:
    try:
        params = {"player_index": PLAYER_INDEX} if PLAYER_INDEX is not None else None
        return requests.get(BASE + path, params=params, timeout=2).json()
    except requests.RequestException:
        return None


def post(path: str, data: dict | None = None) -> dict | None:
    try:
        payload = dict(data or {})
        if PLAYER_INDEX is not None:
            payload["player_index"] = PLAYER_INDEX
        return requests.post(BASE + path, json=payload, timeout=2).json()
    except requests.RequestException:
        return None


def hypot(dx: float, dy: float) -> float:
    return math.hypot(dx, dy)


def wait_for_server() -> None:
    print(f"Waiting for {BASE} ...")
    while True:
        try:
            r = requests.get(BASE + "/health", timeout=2).json()
            if r and r.get("status") == "ok":
                print("Server online.")
                return
        except requests.RequestException:
            pass
        time.sleep(1)


def should_drive(enemies: list[dict], loot: list[dict]) -> bool:
    return bool(enemies or loot)


def read_player() -> tuple[float, float, float, float, bool] | None:
    pos = get("/api/player_pos")
    if pos and pos.get("success"):
        d = pos["data"]
        return (
            float(d["x"]),
            float(d["y"]),
            float(d["health"]),
            float(d.get("max_health", d["health"])),
            bool(d.get("dead")),
        )
    # Missing target means idle; never substitute the first human player.
    return None


def handle_between_round(plan: BuildPlan | None) -> BuildPlan | None:
    state = get("/api/shop")
    if not state or not state.get("success") or state.get("phase") == "idle":
        return plan

    character = state.get("character") or {}
    if character and (plan is None or plan.character != character.get("id")):
        plan = BuildPlan.from_character(character)
        print(f"[build] {plan.explanation}")

    if plan is None:
        return None
    action = choose_action(state, plan)
    if action is None:
        return plan

    result = post("/api/shop/action", action)
    if result and result.get("success"):
        print(f"[shop] {action['action']}: {action['reason']}")
    else:
        error = result.get("error", "no response") if result else "no response"
        print(f"[shop] {action['action']} rejected: {error}")
    return plan


def main() -> None:
    global motion, tactics, PLAYER_INDEX

    parser = argparse.ArgumentParser(description="Run Bon Ho-evy in a co-op slot.")
    parser.add_argument(
        "--player",
        type=int,
        choices=(1, 2, 3, 4),
        default=(
            int(os.environ["BROTATO_PLAYER"])
            if "BROTATO_PLAYER" in os.environ
            else None
        ),
        help="Visible Brotato player number; omit for solo/default P2 behavior",
    )
    args = parser.parse_args()
    PLAYER_INDEX = args.player - 1 if args.player is not None else None

    wait_for_server()
    cfg = HotConfig()
    reloader = CodeReloader()
    motion_state = motion.MotionState()
    learner = Learner()
    persona = resolve_persona()

    def on_code_reload(_modules: list[str]) -> None:
        global motion, tactics
        import motion as motion_mod
        import tactics as tactics_mod

        motion = motion_mod
        tactics = tactics_mod
        nonlocal motion_state
        motion_state = motion.MotionState()

    def on_config_reload() -> None:
        cfg.poll(force=True)

    reloader.start()

    slot = f"Player {args.player}" if args.player is not None else "automatic slot"
    print(f"Bot running as {persona.display_name} in {slot} — Ctrl+C to stop.\n")
    print(f"  {persona.blurb}\n")
    print("  Instant hot-reload: save tactics/motion/tunnel_loot/heuristic_config.json\n")

    voice = Narrator(profile=persona.voice_profile)
    voice.say(random.choice(persona.startup), priority=5, force=True)

    last_gold: float | None = None
    last_action = ""
    had_enemies = False
    low_hp_said = False
    driving = False
    build_plan: BuildPlan | None = None

    try:
        while True:
            reloader.apply_if_pending(on_code=on_code_reload, on_config=on_config_reload)
            cfg.poll()

            player = read_player()
            if player is None:
                learner.suspend()
                if driving:
                    post("/api/release")
                    driving = False
                    print("[idle] menus — control released.")
                build_plan = handle_between_round(build_plan)
                reloader.sleep(0.35)
                reloader.apply_if_pending(on_code=on_code_reload, on_config=on_config_reload)
                continue

            px, py, hp, max_hp, dead = player
            if dead:
                learner.finish(died=True)
                voice.say(random.choice(persona.dead), priority=10, force=True)
                print("Player dead — stopping.")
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
                learner.suspend()
                if driving:
                    post("/api/release")
                    driving = False
                    print("[idle] shop/menu — your controller is yours.")
                build_plan = handle_between_round(build_plan)
                reloader.sleep(0.2)
                reloader.apply_if_pending(on_code=on_code_reload, on_config=on_config_reload)
                continue

            stats = get("/api/stats")
            gold = None
            if stats and stats.get("success"):
                gold = stats["data"].get("gold")
                if last_gold is not None and gold is not None and gold > last_gold:
                    gained = gold - last_gold
                    print(f"  +gold {gained} (total {gold})")
                    if gained >= 2 or random.random() < 0.45:
                        voice.say(random.choice(persona.gold), priority=1)
                last_gold = gold

            reloader.apply_if_pending(on_code=on_code_reload, on_config=on_config_reload)

            now = time.time()
            wave_response = get("/api/wave")
            if wave_response and wave_response.get("success"):
                wave = int(wave_response.get("data", {}).get("current_wave", 0))
                learner.observe(wave, hp, max_hp, gold, time.monotonic())
            else:
                learner.suspend()
            strategy_cfg = learner.config(cfg)
            rdx, rdy, raw_action, aim, coin = tactics.decide_raw(
                px, py, enemies, loot, strategy_cfg
            )
            mx, my, action = motion_state.apply(
                px, py, rdx, rdy, raw_action, now, cfg, enemies, coin=coin
            )

            if action == "TUNNEL" and last_action != "TUNNEL":
                voice.say(random.choice(persona.dodge), priority=3)
            elif action in ("SWEEP", "ARC", "CUT", "ROAM", "OPEN", "BREAK") and last_action != action:
                lines = persona.patterns.get(action if action in persona.patterns else "ZIG")
                if lines:
                    voice.say(random.choice(lines), priority=2)
            elif action in ("GAP", "COIN", "VACUUM", "CLEAR", "DETOUR", "AVOID") and last_action not in (
                "GAP",
                "COIN",
                "VACUUM",
                "CLEAR",
                "DETOUR",
                "AVOID",
            ):
                voice.say(random.choice(persona.vacuum), priority=2)
            elif action == "DODGE" and last_action != "DODGE":
                voice.say(random.choice(persona.dodge), priority=4)

            if hp >= 0 and max_hp > 0:
                if hp / max_hp <= 0.35:
                    if not low_hp_said:
                        voice.say(random.choice(persona.low_hp), priority=6)
                        low_hp_said = True
                else:
                    low_hp_said = False

            if enemies:
                had_enemies = True
            elif had_enemies:
                voice.say(random.choice(persona.wave_clear), priority=3)
                had_enemies = False

            last_action = action
            post("/api/move", {"x": mx, "y": my})
            driving = True
            if aim is not None:
                post("/api/aim", {"x": aim["x"], "y": aim["y"]})

            enemy_d = hypot(aim["x"] - px, aim["y"] - py) if aim else -1.0
            loot_d = tactics.nearest(px, py, loot)[1] if loot else -1.0
            g = f" gold={gold}" if gold is not None else ""
            hp_s = f"{hp:.0f}/{max_hp:.0f}" if hp >= 0 else "?"
            print(
                f"[{persona.display_name}] HP {hp_s}{g} | "
                f"e={len(enemies)} loot={len(loot)} | {raw_action}/{action} "
                f"ed={enemy_d:.0f} ld={loot_d:.0f} pos=({px:.0f},{py:.0f})"
            )
            reloader.sleep(float(cfg["tick_s"]))
            reloader.apply_if_pending(on_code=on_code_reload, on_config=on_config_reload)
    except KeyboardInterrupt:
        print("\nInterrupted.")
    finally:
        learner.finish()  # Interrupted waves do not train the strategy selector.
        reloader.stop()
        post("/api/release")
        voice.shutdown(random.choice(persona.shutdown))
        print("Control released.")


if __name__ == "__main__":
    main()

