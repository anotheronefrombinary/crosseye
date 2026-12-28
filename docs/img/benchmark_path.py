"""Draw the cursor path of one recorded benchmark run. A chart of numeric logs, not a camera image.

Usage:
    uv run python docs/img/benchmark_path.py <benchmark.json> <session-frames.npz> <out.png>
"""

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.collections import LineCollection  # noqa: E402

bench = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
log = np.load(sys.argv[2])
col = {name: log["frames"][:, i] for i, name in enumerate(log["columns"])}
width, height = bench["screen_px"]
radius = bench["target"]["physical_px"] / 2

active = col["state"] == 1
x, y, t = col["cursor_x"][active], col["cursor_y"][active], col["s"][active]

fig, ax = plt.subplots(figsize=(9.6, 6.0), dpi=150)
fig.patch.set_facecolor("#0f1419")
ax.set_facecolor("#161c24")
points = np.column_stack([x, y])
segments = np.stack([points[:-1], points[1:]], axis=1)
gap = np.diff(t) > 0.25  # control was off between these frames: do not join them
lines = LineCollection(segments[~gap], cmap="viridis", linewidths=0.9, alpha=0.9)
lines.set_array(t[:-1][~gap])
ax.add_collection(lines)
for trial in bench["trials"]:
    colour = "#ff7a59" if trial["hit"] else "#888888"
    ax.add_patch(plt.Circle(trial["target_px"], radius, fill=False, color=colour, lw=1.4))
ax.set_xlim(0, width)
ax.set_ylim(height, 0)
ax.set_aspect("equal")
ax.set_xticks([])
ax.set_yticks([])
for side in ax.spines.values():
    side.set_color("#3a4553")
bar = fig.colorbar(lines, ax=ax, fraction=0.03, pad=0.02)
bar.set_label("seconds into the run", color="#c8d1dc")
bar.ax.tick_params(colors="#c8d1dc")
selection = bench["selection"].split("(")[0].strip()
ax.set_title(
    f"Head-only aiming, recorded run of {bench['date'][:10]}: "
    f"{bench['hits_n']} of {bench['trials_n']} targets "
    f"({radius:.0f} px radius, {width}x{height} screen)\n"
    f"selected by {selection}, landing '{bench['user_note']}'; "
    f"median time to select {bench['time_to_select_s_median']} s",
    color="#e6edf3",
    fontsize=10,
)
fig.tight_layout()
fig.savefig(sys.argv[3], facecolor=fig.get_facecolor())
