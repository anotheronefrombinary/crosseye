"""Test doubles. Automated tests never touch the real mouse."""

from __future__ import annotations

from eyemouse.core.types import Button
from eyemouse.platform.base import Rect


class FakeAdapter:
    def __init__(self) -> None:
        self.pos = (960, 600)
        self.calls: list[tuple] = []
        self.physical = False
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

    def physical_mouse_activity(self) -> bool:
        p, self.physical = self.physical, False
        return p

    def foreground_is_elevated(self) -> bool:
        return self.elevated

    @property
    def moves(self) -> list[tuple]:
        return [c for c in self.calls if c[0] == "move"]
