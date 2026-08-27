"""Hot-reload heuristic_config.json without restarting the bot process."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "tick_s": 0.06,
    "pickup_r": 160.0,
    "loot_lock_r": 520.0,
    "near_r": 240.0,
    "danger_r": 70.0,
    "arena_soft": 480.0,
    "arena_hard": 780.0,
    "max_turn": 0.55,
    "pattern_min": 1.4,
    "pattern_max": 2.6,
    "orbit_inner": 160.0,
    "orbit_outer": 280.0,
    "loot_enemy_block_r": 45.0,
    "loot_soft_enemy_r": 100.0,
    "greed": 1.0,
    "buddy_pull": 0.0,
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
            self._mtime = mtime  # avoid spam until next save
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


# Tiny helper for scripts that only need a one-liner
_shared: HotConfig | None = None


def get_config() -> HotConfig:
    global _shared
    if _shared is None:
        _shared = HotConfig()
    return _shared
