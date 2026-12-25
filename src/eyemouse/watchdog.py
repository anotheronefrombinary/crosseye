"""The watchdog: a small separate process that releases held mouse buttons if the
main process dies or stops responding. A crashed process cannot clean up after itself.

The main process starts it and writes one line per message to its standard input
(see core/watchdog_logic.py). The watchdog exits when that pipe closes.
"""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from typing import IO

from eyemouse.core.types import Button
from eyemouse.core.watchdog_logic import WatchdogLogic

FAKE_ENV = "EYEMOUSE_WATCHDOG_FAKE"  # tests: write releases to this file instead of the real mouse


def _release(name: str) -> None:
    fake = os.environ.get(FAKE_ENV)
    if fake:
        with open(fake, "a", encoding="utf-8") as f:
            f.write(f"release {name}\n")
        return
    if sys.platform == "win32":
        from eyemouse.platform.windows import send_button

        send_button(Button(name), False)


def run_watchdog(
    timeout_s: float, stdin: IO[str] | None = None, release: Callable[[str], None] = _release
) -> int:
    """Body of the watchdog process."""
    stream = stdin or sys.stdin
    lines: queue.Queue[str | None] = queue.Queue()

    def reader() -> None:
        for line in stream:
            lines.put(line.strip())
        lines.put(None)

    threading.Thread(target=reader, daemon=True).start()
    logic = WatchdogLogic(timeout_s)
    while True:
        try:
            line = lines.get(timeout=0.2)
        except queue.Empty:
            for name in logic.tick(time.monotonic()):
                release(name)
            continue
        if line is None:
            for name in logic.eof():
                release(name)
            return 0
        logic.feed(time.monotonic(), line)


def watchdog_command(timeout_s: float) -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "watchdog", "--timeout", str(timeout_s)]
    # -P keeps the current directory off the import path of the child process.
    return [sys.executable, "-P", "-m", "eyemouse", "watchdog", "--timeout", str(timeout_s)]


class WatchdogClient:
    """The main process's end: start the watchdog, send heartbeats and button changes."""

    def __init__(self, timeout_s: float) -> None:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self._proc = subprocess.Popen(
            watchdog_command(timeout_s), stdin=subprocess.PIPE, text=True, creationflags=flags
        )
        self._held: frozenset[Button] = frozenset()
        self._lock = threading.Lock()

    def _send(self, line: str) -> None:
        with self._lock:
            try:
                assert self._proc.stdin is not None
                self._proc.stdin.write(line + "\n")
                self._proc.stdin.flush()
            except (OSError, ValueError):
                pass  # the watchdog is gone; the main process carries on

    @property
    def alive(self) -> bool:
        return self._proc.poll() is None

    def heartbeat(self) -> None:
        self._send("H")

    def buttons(self, held: frozenset[Button]) -> None:
        for b in held - self._held:
            self._send(f"D {b.value}")
        for b in self._held - held:
            self._send(f"U {b.value}")
        self._held = held

    def close(self) -> None:
        self.buttons(frozenset())
        with self._lock:
            try:
                if self._proc.stdin:
                    self._proc.stdin.close()
            except OSError:
                pass
        try:
            self._proc.wait(2)
        except subprocess.TimeoutExpired:
            self._proc.kill()
