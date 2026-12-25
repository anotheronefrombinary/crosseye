"""What the watchdog process decides. Pure, so it can be tested without processes.

Protocol, one line per message from the main process:
    H            heartbeat
    D left       a button went down
    U left       a button went up
End of input means the main process is gone.
"""

from __future__ import annotations


class WatchdogLogic:
    def __init__(self, timeout_s: float) -> None:
        self.timeout_s = timeout_s
        self.held: set[str] = set()
        self._last_t: float | None = None

    def feed(self, t: float, line: str) -> None:
        self._last_t = t
        parts = line.split()
        if len(parts) == 2 and parts[0] == "D":
            self.held.add(parts[1])
        elif len(parts) == 2 and parts[0] == "U":
            self.held.discard(parts[1])

    def tick(self, t: float) -> list[str]:
        """Buttons to release now because the main process went silent."""
        if self.held and self._last_t is not None and t - self._last_t > self.timeout_s:
            return self._take()
        return []

    def eof(self) -> list[str]:
        """Buttons to release now because the main process is gone."""
        return self._take()

    def _take(self) -> list[str]:
        out = sorted(self.held)
        self.held.clear()
        return out
