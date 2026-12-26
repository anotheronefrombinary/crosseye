"""One state machine that turns a switch (a wink or another gesture) into clicks and drags.

Rules (docs/brief.md):
- A short press sends one click when it ends. It never waits to see whether another follows.
- A second short press that ends within the double-click time is sent at the same position
  as the first, so the operating system sees a double click. If it ends later than that but
  began within the double window after the first click (held winks take longer), it is sent
  as a double click of its own.
- A press held past the long-press time grabs (drag) and sends no click.
- While dragging, the next press drops.
Pure: it is told the time and the switch events and returns what to do.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum


class Act(Enum):
    CLICK = "click"
    CLICK_SAME_PLACE = "second click of a double click"
    DOUBLE = "double click"  # two clicks sent together
    GRAB = "grab"
    DROP = "drop"


@dataclass(frozen=True)
class Action:
    act: Act
    onset_t: float  # when the gesture that caused it began


class ClickMachine:
    def __init__(
        self,
        long_press_s: float,
        double_click_s: float,
        allow_drag: bool = True,
        double_window_s: float = 0.0,
    ) -> None:
        self.long_press_s = long_press_s
        self.double_click_s = double_click_s
        self.double_window_s = double_window_s
        self.allow_drag = allow_drag
        self.dragging = False
        self._down_t: float | None = None  # onset of the press in progress
        self._grabbed_by_this_press = False
        self._swallow_up = False
        self._last_click_t = -math.inf
        self._last_was_second = False

    def reset(self) -> None:
        """Forget everything (control stopped). The caller releases the button."""
        self.dragging = False
        self._down_t = None
        self._grabbed_by_this_press = False
        self._swallow_up = False
        self._last_click_t = -math.inf

    def cancel_press(self) -> None:
        """The gesture in progress turned out not to be trustworthy: it is not a click.
        A drag that is already under way continues until a later gesture drops it."""
        self._down_t = None
        self._grabbed_by_this_press = False
        self._swallow_up = False

    def step(self, t: float, event: str | None, onset_t: float) -> Action | None:
        """`event` is "down", "up" or None for this frame. At most one action comes back."""
        if event == "down":
            if self.dragging:
                self.dragging = False
                self._swallow_up = True  # the press that drops must not also click
                return Action(Act.DROP, onset_t)
            self._down_t = onset_t
            self._grabbed_by_this_press = False
            return None
        if event == "up":
            if self._swallow_up:
                self._swallow_up = False
                return None
            if self._down_t is None:
                return None
            down_t, self._down_t = self._down_t, None
            if self._grabbed_by_this_press:
                return None  # the long press already grabbed; the drag continues
            # Quick gestures: the system joins two clicks that end close together. Held ones
            # cannot be that close: there it counts how soon after the click the next one began.
            joined = t - self._last_click_t <= self.double_click_s
            soon = down_t - self._last_click_t <= self.double_window_s
            second = (joined or soon) and not self._last_was_second
            self._last_click_t = t
            self._last_was_second = second
            if not second:
                return Action(Act.CLICK, down_t)
            return Action(Act.CLICK_SAME_PLACE if joined else Act.DOUBLE, down_t)
        if (
            self.allow_drag
            and self._down_t is not None
            and not self._grabbed_by_this_press
            and t - self._down_t >= self.long_press_s
        ):
            self._grabbed_by_this_press = True
            self.dragging = True
            return Action(Act.GRAB, self._down_t)
        return None

    def not_a_double(self) -> None:
        """The click just reported as a second one landed somewhere else: it was a first click."""
        self._last_was_second = False
