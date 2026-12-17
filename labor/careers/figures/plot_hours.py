"""Plot weighted weekly-loss rates by former weekly hours."""
import csv
from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

here = Path(__file__).resolve().parent
with (here.parent / "results" / "hours_scores.csv").open() as f:
    data = {
        (r["subset"], r["method"]): r
        for r in csv.DictReader(f)
        if r["mode"] == "effective" and r["survey"] == "all"
    }
groups = ("old_under35", "old_35_39", "old_40", "old_over40")
pos = np.arange(len(groups))[::-1]
labels = [f"{label}  (n = {data[g, 'previous']['n']})"
          for g, label in zip(groups, ("<35", "35–39", "40", ">40"))]
mpl.rcParams.update({
    "font.size": 9, "pdf.fonttype": 42, "font.family": "DejaVu Sans",
    "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
    "axes.spines.bottom": False, "axes.labelcolor": "#122e45",
    "xtick.color": "#233d51", "ytick.color": "#233d51",
})
fig, ax = plt.subplots(figsize=(6.65, 2.92))
fig.subplots_adjust(left=.208, right=.973, top=.853, bottom=.166)
for i in (1, 3):
    ax.axhspan(i-.5, i+.5, color="#f1f5f8", zorder=-2)
for k, col, label, dy, marker, color in (
    ("previous", "observed", "Survey", .27, "o", "#142c45"),
    ("previous", "predicted", "Previous model", .09, "s", "#b44f13"),
    ("direct", "predicted", "Direct risk", -.09, "D", "#2266b0"),
    ("split", "predicted", "Hours × effective rate", -.27, "^", "#008069"),
):
    rates = [float(data[g, k][col]) * 100 for g in groups]
    ax.scatter(rates, pos + dy, s=24 if marker in ("^", "o") else 18, marker=marker,
               edgecolor="white", linewidth=.45, color=color, zorder=4, label=label)
ax.set_yticks(pos, labels)
ax.set_xticks(np.arange(0, 71, 10))
ax.set_xlim(0, 70)
ax.set_ylim(-.5, 3.5)
ax.grid(axis="x", color="#ccd7df", linewidth=.65)
ax.tick_params(length=0, pad=3)
ax.set_ylabel("Prior hours per week", labelpad=5)
ax.set_xlabel("Workers losing at least 20% of real weekly pay (%)", labelpad=4)
fig.legend(loc="upper center", columnspacing=1.2, handletextpad=.32, handlelength=1.3,
           ncol=4, frameon=False, borderaxespad=.27)
for suffix in ("pdf", "png"):
    fig.savefig(here / ("hours." + suffix), dpi=190, metadata={"Creator": "plot_hours.py"})
