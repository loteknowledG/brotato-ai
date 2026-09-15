"""Hot-reload heuristic_config.json without restarting the bot process."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "tick_s": 0.05,
    "danger_r": 55.0,
    "loot_hold_r": 24.0,
    "vacuum_r": 80.0,
    "arena_cx": 600.0,
    "arena_cy": 780.0,
    "arena_min_x": 40.0,
    "arena_max_x": 1160.0,
    "arena_min_y": 50.0,
    "arena_max_y": 1500.0,
    "corner_margin": 140.0,
    "tunnel_lane_r": 72.0,
    "tunnel_spread_deg": 75.0,
    "tunnel_samples": 15,
    "tunnel_min_align": 0.2,
    "barge_depth": 1,
    "enemy_body_r": 28.0,
    "avoid_enemy_r": 280.0,
    "wall_slice_w": 55.0,
    "commit_s": 0.48,
    "break_commit_s": 0.9,
    "max_turn_deg": 26.0,
    "circle_window_s": 1.3,
    "circle_net_max": 58.0,
    "circle_path_min": 165.0,
    "leg_min_s": 0.55,
    "leg_max_s": 1.35,
    "leg_spread_deg": 110.0,
    "wander_weight": 0.42,
    "arc_rate": 0.14,
    "surround_r": 210.0,
    "surround_sectors": 3,
    "surround_min": 6,
    "open_scan": 12,
}

CONFIG_PATH = Path(__file__).resolve().parent / "heuristic_config.json"


class HotConfig:
    """Polls a JSON file; call poll() each tick (or every N ticks)."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or CONFIG_PATH
        self.data: dict[str, Any] = dict(DEFAULTS)
        self._mtime: float = -1.0
        self.version: int = 0
        self.poll(force=True)

    def poll(self, force: bool = False) -> bool:
        """Reload if file changed. Returns True when values updated."""
        try:
            mtime = self.path.stat().st_mtime
        except OSError:
            if force and self.version == 0:
                self.data = dict(DEFAULTS)
                self.version = 1
            return False

        if not force and mtime == self._mtime:
            return False

        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"[config] reload failed: {exc}", flush=True)
            self._mtime = mtime
            return False

        merged = dict(DEFAULTS)
        for key, value in raw.items():
            if key in DEFAULTS and key != "notes":
                merged[key] = type(DEFAULTS[key])(value)
        self.data = merged
        self._mtime = mtime
        self.version += 1
        print(f"[config] reloaded v{self.version} from {self.path.name}", flush=True)
        return True

    def get(self, key: str) -> Any:
        return self.data.get(key, DEFAULTS.get(key))

    def __getitem__(self, key: str) -> Any:
        return self.get(key)


_shared: HotConfig | None = None


def get_config() -> HotConfig:
    global _shared
    if _shared is None:
        _shared = HotConfig()
    return _shared
