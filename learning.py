"""Persistent, bounded strategy selection from real wave outcomes.

This is a small UCB bandit, not a neural network or an input controller.
Only the emergency-distance threshold changes; movement safety stays fixed.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

PROFILES = {"balanced": 140.0, "cautious": 180.0, "collector": 110.0}
DEFAULT_PATH = Path(__file__).resolve().parent / "learning_state.json"


class StrategyConfig:
    def __init__(self, base, profile):
        self.base, self.profile = base, profile

    def __getitem__(self, key):
        if key == "danger_r":
            return max(float(self.base[key]), PROFILES[self.profile])
        return self.base[key]

    def get(self, key):
        return self[key]


class Learner:
    def __init__(self, path=DEFAULT_PATH):
        self.path = Path(path)
        self.state = {"version": 1, "contexts": {}}
        self.wave = None
        self.context = None
        self.profile = "balanced"
        self.previous = None
        self.seconds = self.damage = self.gold = 0.0
        self.writable = True
        if self.path.exists():
            try:
                state = json.loads(self.path.read_text(encoding="utf-8"))
                if state["version"] != 1 or not isinstance(state["contexts"], dict):
                    raise ValueError("unsupported learning state")
                for profiles in state["contexts"].values():
                    for name in PROFILES:
                        record = profiles[name]
                        if (type(record["count"]) is not int or record["count"] < 0
                                or not math.isfinite(record["mean"])):
                            raise ValueError("invalid strategy statistics")
                self.state = state
            except (OSError, ValueError, KeyError, TypeError) as exc:
                # Preserve unreadable history; do not silently overwrite it.
                self.writable = False
                print(f"[learn] History could not be loaded; saving disabled: {exc}")

    def _records(self):
        return self.state["contexts"].setdefault(
            self.context, {name: {"count": 0, "mean": 0.0} for name in PROFILES})

    def _choose(self):
        records = self._records()
        # Try each bounded strategy before favoring the best observed reward.
        for name, record in records.items():
            if record["count"] == 0:
                return name
        total = sum(r["count"] for r in records.values())
        return max(records, key=lambda name: records[name]["mean"] +
                   math.sqrt(2 * math.log(total) / records[name]["count"]))

    def observe(self, wave, hp, max_hp, gold, now):
        if wave <= 0 or max_hp <= 0:
            self.suspend()
            return
        if wave != self.wave:
            if self.wave is not None:
                self.finish(completed=wave > self.wave)
            self.wave = wave
            self.context = str((wave - 1) // 5)  # Separate early and late waves.
            self.profile = self._choose()
            print(f"[learn] Wave {wave}: {self.profile} (dodge radius {PROFILES[self.profile]:.0f})")
        if self.previous is not None:
            old_hp, old_max, old_gold, old_time = self.previous
            gap = now - old_time
            # Don't count menus, stalls, reconnects, or pauses as survival.
            if 0 <= gap <= 1.0:
                self.seconds += gap
                self.damage += max(0, old_hp-hp-max(0,old_max-max_hp))/old_max
                if gold is not None and old_gold is not None:
                    self.gold += max(0, gold-old_gold)
        self.previous = (hp, max_hp, gold, now)

    def suspend(self):
        self.previous = None

    def config(self, base):
        return StrategyConfig(base, self.profile)

    def finish(self, *, completed=False, died=False):
        if self.wave is None:
            return
        # Aborted runs and tiny fragments aren't reliable training episodes.
        if (completed or died) and self.seconds >= 3:
            gold_rate = min(1.0, self.gold / max(1, self.seconds) / 4)
            reward = (1.0 if completed else -1.0) - min(2.0,self.damage)*1.5 + gold_rate*0.25
            record = self._records()[self.profile]
            record["count"] += 1
            record["mean"] += (reward-record["mean"])/record["count"]
            self.state["last_episode"] = {
                "wave":self.wave, "profile":self.profile, "seconds":round(self.seconds,2),
                "damage_fraction":round(self.damage,3), "gold":self.gold,
                "died":died, "completed":completed, "reward":round(reward,3)}
            self._save()
            print(f"[learn] {self.profile}: reward {reward:.2f}, samples {record['count']}")
        self.wave = None
        self.previous = None
        self.seconds = self.damage = self.gold = 0.0

    def _save(self):
        if not self.writable:
            return
        temp = self.path.with_suffix(".tmp")
        try:
            temp.write_text(json.dumps(self.state, indent=2)+"\n",encoding="utf-8")
            os.replace(temp, self.path)
        except OSError as exc:
            print(f"[learn] Could not save history: {exc}")
