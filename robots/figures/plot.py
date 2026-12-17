"""Render at 6.75 inches for a two-column page."""

from pathlib import Path
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.ticker import MultipleLocator

HERE = Path(__file__).resolve().parent
plt.rcParams.update(
    {
        "font.size": 9.5,
        "axes.labelsize": 10,
        "pdf.fonttype": 42,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "xtick.labelsize": 9,
        "ytick.labelsize": 9,
    }
)
d = pd.read_csv(HERE.parent / "results/calibration.csv")
fig, axes = plt.subplots(1, 2, figsize=(6.75, 2.86))
fig.subplots_adjust(left=0.100, right=0.982, top=0.83, bottom=0.20, wspace=0.33)
for ax, outcome, ylabel in zip(
    axes,
    ["cut", "expand"],
    ["Net workforce reduction (%)", "Output and employment up (%)"],
):
    f = d[d.event == outcome].sort_values("group")
    x = f.group.to_numpy()
    p = f.observed.to_numpy() * 100
    ax.set_axisbelow(True)
    ax.grid(axis="y", color="#d9dfe3", lw=0.55)
    obs = ax.errorbar(
        x,
        p,
        yerr=[p - 100 * f.low, 100 * f.high - p],
        fmt="o-",
        color="#006395",
        lw=1.6,
        ms=5,
        elinewidth=1.05,
        capsize=3,
        zorder=3,
    )
    (mean,) = ax.plot(
        x, 100 * f.predicted, "^--", color="#b34810", lw=1.5, ms=5, zorder=4
    )
    ax.set(
        ylabel=ylabel,
        ylim=(0, 82),
        xlim=(0.68, 4.32),
        xlabel="Within-year forecast quartile",
    )
    ax.set_xticks(x, ["Lowest", "2", "3", "Highest"])
    ax.yaxis.set_major_locator(MultipleLocator(20))
    ax.tick_params(length=3, pad=3)
fig.legend(
    [obs, mean],
    ["Observed share (95% Wilson interval)", "Mean forecast"],
    loc="upper center",
    frameon=False,
    ncol=2,
    bbox_to_anchor=(0.53, 1.0),
)
for ext in ["pdf", "png"]:
    fig.savefig(
        HERE / ("forecast." + ext),
        dpi=240,
        metadata={"CreationDate": None} if ext == "pdf" else None,
    )
