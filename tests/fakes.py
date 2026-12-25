"""Test doubles. Automated tests never touch the real mouse."""

from __future__ import annotations

from eyemouse.core.types import Button
from eyemouse.platform.base import Rect


class FakeAdapter:
    def __init__(self) -> None:
        self.pos = (960, 600)
        self.calls: list[tuple] = []
        self.physical = False
        self.modifiers = False
        self.elevated = False
        self.refuse = False
        self._displays = [Rect(0, 0, 1920, 1200), Rect(1920, 0, 3840, 1080)]

    def displays(self) -> list[Rect]:
        return self._displays

    def cursor_pos(self) -> tuple[int, int]:
        return self.pos

    def move_to(self, x: int, y: int) -> bool:
        self.calls.append(("move", x, y))
        if self.refuse:
            return False
        self.pos = (x, y)
        return True

    def button(self, button: Button, down: bool) -> bool:
        self.calls.append(("button", button, down))
        return not self.refuse

    def modifier_keys_down(self) -> bool:
        return self.modifiers

    def physical_mouse_activity(self) -> bool:
        p, self.physical = self.physical, False
        return p

    def foreground_is_elevated(self) -> bool:
        return self.elevated

    @property
    def moves(self) -> list[tuple]:
        return [c for c in self.calls if c[0] == "move"]


class FakeInputAdapter(FakeAdapter):
    """FakeAdapter plus the hotkey and lifecycle methods the runtime uses."""

    raw_input_ok = True

    def __init__(self) -> None:
        super().__init__()
        self.hotkey_errors: list[str] = []
        self.hotkeys: list = []

    def add_hotkey(self, modifiers, key, callback) -> None:
        self.hotkeys.append((modifiers, key, callback))

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass


class FakeCamera:
    """Synthetic noise frames at about 30 fps. No real camera is opened."""

    ok = True

    def __init__(self) -> None:
        import numpy as np

        self.probe = [{"mode": "fake", "fps": 30.0, "chosen": True}]
        self._rng = np.random.default_rng(0)
        self._seq = 0

    def start(self, wait_s: float = 0.0) -> bool:
        return True

    def stop(self) -> None:
        pass

    def newest(self, after_seq: int, timeout: float):
        import time

        import numpy as np

        time.sleep(1 / 30)
        self._seq += 1
        return self._seq, self._rng.integers(0, 255, (480, 640, 3), dtype=np.uint8), time.perf_counter()


class FakeWatchdog:
    def __init__(self) -> None:
        self.beats = 0

    def heartbeat(self) -> None:
        self.beats += 1

    def buttons(self, held) -> None:
        pass

    def close(self) -> None:
        pass
