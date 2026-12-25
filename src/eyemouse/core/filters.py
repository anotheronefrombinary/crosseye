"""One Euro filter, driven by timestamps so it behaves the same at any frame rate."""

from __future__ import annotations

import math


def _alpha(cutoff_hz: float, dt: float) -> float:
    tau = 1.0 / (2.0 * math.pi * cutoff_hz)
    return 1.0 / (1.0 + tau / dt)


class OneEuroFilter:
    """Casiez, Roussel, Vogel (2012). Smooths hard when slow, follows closely when fast."""

    def __init__(self, min_cutoff_hz: float, beta: float, d_cutoff_hz: float) -> None:
        self.min_cutoff_hz = min_cutoff_hz
        self.beta = beta
        self.d_cutoff_hz = d_cutoff_hz
        self.reset()

    def reset(self) -> None:
        self._t: float | None = None
        self._raw = 0.0
        self._x = 0.0
        self._dx = 0.0

    @property
    def speed(self) -> float:
        """Smoothed rate of change, in input units per second."""
        return self._dx

    def __call__(self, t: float, x: float) -> float:
        if self._t is None:
            self._t, self._raw, self._x, self._dx = t, x, x, 0.0
            return x
        if t <= self._t:
            return self._x
        dt = t - self._t
        # Speed from raw sample to raw sample, as in the original filter. Using the
        # filtered value here would make the speed depend on the frame rate.
        raw_dx = (x - self._raw) / dt
        self._t, self._raw = t, x
        self._dx += _alpha(self.d_cutoff_hz, dt) * (raw_dx - self._dx)
        cutoff = self.min_cutoff_hz + self.beta * abs(self._dx)
        self._x += _alpha(cutoff, dt) * (x - self._x)
        return self._x
