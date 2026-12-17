"""Rebuild the paper figure from firm-paired bootstrap comparisons."""

from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
mpl.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 9,
        "axes.labelsize": 9,
        "pdf.fonttype": 42,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.left": False,
        "axes.edgecolor": "#A2ADB3",
        "xtick.color": "#273E4B",
        "ytick.color": "#273E4B",
        "axes.labelcolor": "#132A38",
    }
)
s = pd.read_csv(HERE.parent / "results" / "changes.csv").set_index(
    ["reference", "metric", "sample"]
)
fig, axes = plt.subplots(1, 3, figsize=(7.05, 2.47), sharey=True, sharex=True)
rows = ["first", "repeat", "short"]
labels = ["First import\n2006–09", "Repeat import\n2006–09", "First import\n2010"]
y = np.arange(3)[::-1]
for ax, (metric, label) in zip(
    axes,
    [
        ("brier", "Brier reduction"),
        ("auc_cut", "Job loss AUC gain"),
        ("auc_expand", "Expansion AUC gain"),
    ],
):
    ax.set(
        xlim=(-0.265, 0.265),
        ylim=(-0.5, 2.5),
        yticks=y,
        yticklabels=labels,
        xticks=[-0.2, 0, 0.2],
        xticklabels=["−0.2", "0", "+0.2"],
        xlabel=label,
    )
    ax.tick_params(axis="y", length=0, pad=7)
    ax.tick_params(axis="x", length=2.5)
    ax.axvline(0, color="#5B717E", lw=0.9, ls="--")
    for j in (0.5, 1.5):
        ax.axhline(j, color="#DCE3E6", lw=0.65)
    for ref, dy, color, marker, title in [
        ("original", 0.14, "#085D84", "o", "Updated vs. original"),
        ("history", -0.14, "#B44717", "D", "Updated vs. historical rates"),
    ]:
        a = s.loc[[(ref, metric, k) for k in rows]]
        point = a.delta.to_numpy()
        ci = np.vstack((point - a.low.to_numpy(), a.high.to_numpy() - point))
        if metric == "brier":
            point, ci = -point, ci[::-1]
        ax.errorbar(
            point,
            y + dy,
            xerr=ci,
            fmt=marker,
            color=color,
            ms=4.5,
            elinewidth=1.35,
            capsize=2.5,
            mew=1.1,
            markeredgecolor="white",
            label=title,
        )
fig.subplots_adjust(top=0.815, bottom=0.218, left=0.158, right=0.991, wspace=0.11)
fig.legend(
    *axes[0].get_legend_handles_labels(),
    loc="upper center",
    ncol=2,
    frameon=False,
    bbox_to_anchor=(0.558, 1.017),
    columnspacing=1.8,
    handletextpad=0.55,
)
fig.savefig(HERE / "transfer.pdf", metadata={"CreationDate": None, "ModDate": None})
fig.savefig(HERE / "transfer.png", dpi=180)
