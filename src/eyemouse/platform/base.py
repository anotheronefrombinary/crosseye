"""The one interface that all operating-system code sits behind.

To support another system, implement `OSAdapter` (see docs/adding-an-os-adapter.md).
All coordinates are physical pixels in the virtual desktop that spans every display.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from eyemouse.core.types import Button


@dataclass(frozen=True)
class Rect:
    left: int
    top: int
    right: int  # exclusive
    bottom: int  # exclusive

    def contains(self, x: int, y: int) -> bool:
        return self.left <= x < self.right and self.top <= y < self.bottom

    def clamp(self, x: int, y: int) -> tuple[int, int]:
        return min(max(x, self.left), self.right - 1), min(max(y, self.top), self.bottom - 1)

    @property
    def centre(self) -> tuple[int, int]:
        return (self.left + self.right) // 2, (self.top + self.bottom) // 2


def clamp_to_displays(x: int, y: int, displays: list[Rect]) -> tuple[int, int]:
    """The nearest point that is on some display (displays may differ in size and position)."""
    best: tuple[int, int] | None = None
    best_d = -1
    for r in displays:
        if r.contains(x, y):
            return x, y
        cx, cy = r.clamp(x, y)
        d = (cx - x) ** 2 + (cy - y) ** 2
        if best is None or d < best_d:
            best, best_d = (cx, cy), d
    if best is None:
        raise ValueError("no displays")
    return best


class OSAdapter(Protocol):
    def displays(self) -> list[Rect]:
        """All displays, primary first, in physical pixels."""

    def cursor_pos(self) -> tuple[int, int]:
        """Where the cursor is now."""

    def move_to(self, x: int, y: int) -> bool:
        """Move the cursor. False if the system refused (for example an administrator window)."""

    def button(self, button: Button, down: bool) -> bool:
        """Press or release a mouse button at the cursor. False if the system refused."""

    def physical_mouse_activity(self) -> bool:
        """True if a physical pointing device was used since the last call. Never true for our own input."""

    def modifier_keys_down(self) -> bool:
        """True while Ctrl, Alt, Shift or the system key is held. A click sent then would be
        a modified click (Ctrl+click and so on)."""

    def foreground_is_elevated(self) -> bool:
        """True if the window in front belongs to a process we are not allowed to control."""
