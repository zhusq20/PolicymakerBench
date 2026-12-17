"""Changes in closing headcount for the same 241 firms across both years."""

from pathlib import Path
import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import numpy as np

HERE = Path(__file__).resolve().parent
mpl.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 9.5,
        "pdf.fonttype": 42,
        "axes.spines.left": False,
        "axes.spines.right": False,
        "axes.spines.top": False,
        "axes.edgecolor": "#9CAEBB",
        "text.color": "#122A38",
        "axes.labelcolor": "#122A38",
        "xtick.color": "#203748",
        "ytick.color": "#203748",
    }
)
d = pd.read_csv(HERE.parent / "results/transitions.csv")
t = d.pivot_table(
    index="import_year", columns="next_year", values="n", aggfunc="sum"
).loc[["down", "flat", "up"]]
assert t.to_numpy().sum() == 241
fig, ax = plt.subplots(figsize=(6.95, 2.55))
y = np.arange(3)[::-1]
left = np.zeros(3)
for col, label, c in [
    ("down", "Down in 2007", "#B8512A"),
    ("flat", "Unchanged in 2007", "#A6B8C1"),
    ("up", "Up in 2007", "#156984"),
]:
    ax.barh(y, t[col], left=left, color=c, label=label, height=0.59)
    left += t[col].to_numpy()
ax.set_yticks(y, ["Down in 2006", "Unchanged in 2006", "Up in 2006"])
ax.set(
    xlabel="Firms (count)",
    xlim=(0, 125),
    xticks=np.arange(0, 125, 20),
    ylim=(-0.52, 2.52),
)
ax.grid(axis="x", color="#DEE5E8", lw=0.7)
ax.set_axisbelow(True)
ax.tick_params(axis="y", length=0, pad=7)
ax.legend(
    loc="lower center",
    bbox_to_anchor=(0.46, 1.02),
    frameon=False,
    ncol=3,
    handlelength=1.45,
    handletextpad=0.55,
    columnspacing=1.6,
    fontsize=9.2,
)
fig.subplots_adjust(left=0.223, right=0.987, bottom=0.223, top=0.805)
fig.savefig(HERE / "directions.pdf", metadata={"CreationDate": None, "ModDate": None})
fig.savefig(HERE / "directions.png", dpi=175)
