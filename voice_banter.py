"""Echo Mirage voice banter for the Brotato bot.

Speaks short lines via echo-mirage-cyberdeck/tools/voice_profile.py
without blocking the gameplay loop.
"""

from __future__ import annotations

import os
import queue
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

DEFAULT_VOICE_PROFILE_PY = Path(r"D:\dev\echo-mirage-cyberdeck\tools\voice_profile.py")
DEFAULT_PROFILE = "bon-ho-evy"
DEFAULT_COOLDOWN_S = 5.0
MAX_CHARS = 100

_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F9FF"
    "\U00002700-\U000027BF"
    "\U0001F600-\U0001F64F"
    "\U00002600-\U000026FF"
    "]+",
    flags=re.UNICODE,
)


def _clean(text: str) -> str:
    text = _EMOJI_RE.sub("", text)
    text = " ".join(text.split())
    if len(text) > MAX_CHARS:
        text = text[: MAX_CHARS - 1].rstrip() + "."
    return text


def resolve_voice_profile_py() -> Path:
    override = os.environ.get("VOICE_PROFILE_PY", "").strip()
    if override:
        return Path(override)
    return DEFAULT_VOICE_PROFILE_PY


def resolve_profile_name() -> str:
    return os.environ.get("BROTATO_VOICE", DEFAULT_PROFILE).strip() or DEFAULT_PROFILE


def resolve_python() -> str:
    """Prefer a Python that can import pygame/edge_tts; fall back to current."""
    override = os.environ.get("BROTATO_VOICE_PYTHON", "").strip()
    if override:
        return override
    # py -3 launcher is reliable on this machine for Echo Mirage deps
    return "py"


class Narrator:
    """Background TTS worker. say() never blocks the caller."""

    def __init__(
        self,
        profile: str | None = None,
        cooldown_s: float = DEFAULT_COOLDOWN_S,
        enabled: bool | None = None,
    ) -> None:
        if enabled is None:
            enabled = os.environ.get("BROTATO_VOICE_OFF", "").strip().lower() not in (
                "1",
                "true",
                "yes",
            )
        self.enabled = enabled
        self.profile = profile or resolve_profile_name()
        self.cooldown_s = cooldown_s
        self.voice_py = resolve_voice_profile_py()
        self.python = resolve_python()

        self._q: queue.Queue[tuple[int, float, str]] = queue.Queue(maxsize=8)
        self._busy = False
        self._last_spoke = 0.0
        self._last_line = ""
        self._stop = threading.Event()
        self._worker: threading.Thread | None = None

        if self.enabled:
            self._worker = threading.Thread(target=self._run, name="brotato-voice", daemon=True)
            self._worker.start()

    @property
    def busy(self) -> bool:
        return self._busy

    def say(self, line: str, *, priority: int = 0, force: bool = False) -> bool:
        """Queue a line. Higher priority wins. Returns False if dropped."""
        if not self.enabled:
            return False
        text = _clean(line)
        if not text:
            return False
        now = time.time()
        if not force:
            if text == self._last_line and (now - self._last_spoke) < self.cooldown_s * 2:
                return False
            if priority <= 0 and self._busy:
                return False
            if priority <= 0 and (now - self._last_spoke) < self.cooldown_s:
                return False

        item = (priority, now, text)
        try:
            self._q.put_nowait(item)
            return True
        except queue.Full:
            # Drop oldest low-priority by draining one, then retry once
            try:
                self._q.get_nowait()
            except queue.Empty:
                return False
            try:
                self._q.put_nowait(item)
                return True
            except queue.Full:
                return False

    def shutdown(self, farewell: str | None = "Control released.") -> None:
        if farewell:
            self.say(farewell, priority=10, force=True)
        self._stop.set()
        if self._worker and self._worker.is_alive():
            self._worker.join(timeout=8.0)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                priority, _ts, text = self._q.get(timeout=0.25)
            except queue.Empty:
                continue

            # If several piled up, keep the highest priority newest
            best = (priority, text)
            while True:
                try:
                    p2, _t2, text2 = self._q.get_nowait()
                    if p2 >= best[0]:
                        best = (p2, text2)
                except queue.Empty:
                    break

            self._speak(best[1])

    def _speak(self, text: str) -> None:
        if not self.voice_py.is_file():
            print(f"[voice] missing voice_profile.py: {self.voice_py}", flush=True)
            return

        self._busy = True
        try:
            if self.python.lower() in ("py", "py.exe"):
                cmd = [
                    self.python,
                    "-3",
                    str(self.voice_py),
                    "speak",
                    self.profile,
                    "--",
                    text,
                ]
            else:
                cmd = [self.python, str(self.voice_py), "speak", self.profile, "--", text]

            print(f"[voice:{self.profile}] {text}", flush=True)
            subprocess.run(
                cmd,
                check=False,
                timeout=60,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
            self._last_spoke = time.time()
            self._last_line = text
        except subprocess.TimeoutExpired:
            print("[voice] speak timed out", flush=True)
        except OSError as exc:
            print(f"[voice] speak failed: {exc}", flush=True)
        finally:
            self._busy = False
