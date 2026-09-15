"""Hot-reload tactics + config — background watch, apply on next tick."""

from __future__ import annotations

import importlib
import sys
import threading
import time
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent

WATCH_MODULES = ("pathing", "tactics", "motion", "tunnel_loot", "config_reload")
CONFIG_FILE = "heuristic_config.json"
DEFAULT_POLL_S = 0.06


class CodeReloader:
    """
    Background thread detects saves immediately (~60ms).
    Main loop calls apply_if_pending() — safe single-threaded reload.
    """

    def __init__(self, root: Path | None = None, poll_s: float = DEFAULT_POLL_S) -> None:
        self.root = root or ROOT
        self.poll_s = poll_s
        self._mtimes: dict[str, float] = {}
        self._pending = threading.Event()
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self.version = 0
        self._snapshot()
        self._thread = threading.Thread(target=self._watch_loop, name="code-reload", daemon=True)

    def _module_path(self, name: str) -> Path:
        return self.root / f"{name}.py"

    def _config_path(self) -> Path:
        return self.root / CONFIG_FILE

    def _snapshot(self) -> None:
        for name in WATCH_MODULES:
            try:
                self._mtimes[f"py:{name}"] = self._module_path(name).stat().st_mtime
            except OSError:
                self._mtimes[f"py:{name}"] = -1.0
        try:
            self._mtimes["json:config"] = self._config_path().stat().st_mtime
        except OSError:
            self._mtimes["json:config"] = -1.0

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._pending.set()

    def _peek(self) -> tuple[list[str], bool]:
        """Return (changed_py_modules, config_changed) without updating mtimes."""
        py_changed: list[str] = []
        for name in WATCH_MODULES:
            key = f"py:{name}"
            try:
                mtime = self._module_path(name).stat().st_mtime
            except OSError:
                continue
            if mtime != self._mtimes.get(key, -1.0):
                py_changed.append(name)

        config_changed = False
        try:
            cm = self._config_path().stat().st_mtime
            config_changed = cm != self._mtimes.get("json:config", -1.0)
        except OSError:
            pass

        return py_changed, config_changed

    def _watch_loop(self) -> None:
        while not self._stop.is_set():
            py, config = self._peek()
            if py or config:
                self._pending.set()
            time.sleep(self.poll_s)

    def _reload_modules(self, changed: list[str]) -> list[str]:
        if "tunnel_loot" in changed and "tactics" not in changed:
            changed.append("tactics")
        if "pathing" in changed:
            for dep in ("tunnel_loot", "tactics", "motion"):
                if dep not in changed:
                    changed.append(dep)
        if "config_reload" in changed:
            for dep in ("tactics", "motion"):
                if dep not in changed:
                    changed.append(dep)

        order = sorted(set(changed), key=lambda n: (0 if n == "config_reload" else 1, n))
        for name in order:
            mod = sys.modules.get(name)
            if mod is None:
                importlib.import_module(name)
            else:
                importlib.reload(mod)
            try:
                self._mtimes[f"py:{name}"] = self._module_path(name).stat().st_mtime
            except OSError:
                pass

        self.version += 1
        print(f"[code] reloaded v{self.version}: {', '.join(order)}", flush=True)
        return order

    def apply_if_pending(
        self,
        on_code: Callable[[list[str]], None] | None = None,
        on_config: Callable[[], None] | None = None,
    ) -> bool:
        if not self._pending.is_set():
            return False

        with self._lock:
            self._pending.clear()
            py_changed, config_changed = self._peek()
            modules: list[str] = []
            if py_changed:
                modules = self._reload_modules(list(py_changed))
            if config_changed:
                try:
                    self._mtimes["json:config"] = self._config_path().stat().st_mtime
                except OSError:
                    pass

        if modules and on_code:
            on_code(modules)
        if config_changed and on_config:
            on_config()
            print("[config] reloaded (instant)", flush=True)

        return bool(modules or config_changed)

    def sleep(self, seconds: float) -> None:
        """Sleep in short slices so reload fires during idle/menu waits."""
        end = time.time() + seconds
        while time.time() < end:
            time.sleep(min(self.poll_s, max(0.0, end - time.time())))
