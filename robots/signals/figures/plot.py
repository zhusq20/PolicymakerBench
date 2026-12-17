"""Plot the same 108 firms under two employment comparisons."""

from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
mpl.rcParams.update(
    {
        "font.size": 9.5,
        "font.family": "DejaVu Sans",
        "pdf.fonttype": 42,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.left": False,
        "axes.edgecolor": "#9CAEBB",
        "axes.labelcolor": "#182B3D",
        "text.color": "#182B3D",
        "xtick.color": "#203748",
        "ytick.color": "#203748",
    }
)
p = pd.read_csv(HERE.parent / "results/forward.csv")
g = (
    p.query("outcome=='from_closing' and subset=='up_annual_cut'")
    .groupby("model")
    .sum(numeric_only=True)
)
g = g.loc[["v2", "end_only", "v3"]]
assert g.n.eq(108).all() and g.cut_n.eq(89).all()
fig, ax = plt.subplots(figsize=(6.9, 2.43))
y = np.array([2, 1, 0])
ax.barh(
    y, g.found, height=0.56, color="#11658A", label="Below prior year-end (89 firms)"
)
ax.barh(
    y,
    g.false_alarm,
    left=g.found,
    height=0.56,
    color="#D98837",
    label="At or above prior year-end (19 firms)",
)
ax.set_yticks(y, ["Previous model", "+ Year-end gap", "+ All signals"])
ax.set(
    xlim=(0, 40),
    xticks=np.arange(0, 41, 5),
    xlabel="Firms predicted to reduce employment (count)",
    ylim=(-0.55, 2.55),
)
ax.tick_params(axis="y", length=0, pad=7)
ax.grid(axis="x", color="#DFE6EA", lw=0.6)
ax.set_axisbelow(True)
ax.legend(
    loc="lower center",
    bbox_to_anchor=(0.43, 1.005),
    frameon=False,
    ncol=2,
    fontsize=9.1,
    columnspacing=1.4,
    handlelength=1.4,
    handletextpad=0.55,
)
fig.subplots_adjust(top=0.82, left=0.217, right=0.975, bottom=0.23)
fig.savefig(HERE / "staffing.pdf", metadata={"CreationDate": None, "ModDate": None})
fig.savefig(HERE / "staffing.png", dpi=175)
