"""Render at the intended 6.4-inch text width."""

import csv
import gzip
from pathlib import Path
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

here = Path(__file__).resolve().parent
with gzip.open(here.parent / "raw/main_paths.csv.gz", "rt") as handle:
    records = [
        r
        for r in csv.DictReader(handle)
        if r["metric"] == "unemp_pp" and r["horizon"] == "4"
    ]
years = np.arange(2010, 2017)
groups = [[r for r in records if int(r["origin"]) == y] for y in years]
observed = np.array([float(g[0]["actual"]) for g in groups])
forecasts = np.array([[float(r["forecast"]) for r in g] for g in groups])
assert forecasts.shape == (7, 64)
with gzip.open(here.parent / "raw/ar1.csv.gz", "rt") as handle:
    ar1 = {
        int(r["origin"]): float(r["forecast"])
        for r in csv.DictReader(handle)
        if r["metric"] == "unemp_pp" and r["h"] == "4"
    }
low, high = np.quantile(forecasts, [0.1, 0.9], axis=1)
fig, ax = plt.subplots(figsize=(6.4, 3.22))
ax.spines[["top", "right", "left"]].set_visible(False)
ax.spines["bottom"].set_color("#bcc4cb")
ax.tick_params(axis="both", length=0, pad=5, colors="#344358", labelsize=9.5)
ax.set_axisbelow(True)
ax.grid(axis="y", color="#e3e8ed", linewidth=0.7)
ax.axhline(0, linewidth=1.0, color="#8997a5")
ax.set_xticks(years)
ax.set_ylim(-1.55, 2.52)
ax.set_xlim(2009.62, 2016.38)
ax.set_xlabel("Forecast origin (Q4, one year ahead)", fontsize=10.2, labelpad=5)
ax.set_ylabel("Unemployment change (pp)", fontsize=9.5, labelpad=6)
ax.plot(
    years,
    observed,
    marker="o",
    markersize=5.5,
    lw=1.9,
    color="#ad421a",
    label="Observed",
)
ax.plot(
    years,
    forecasts.mean(axis=1),
    marker="s",
    markersize=4.4,
    lw=1.9,
    ls="--",
    color="#065376",
    label="BeforeIT mean",
)
ax.plot(
    years,
    [ar1[y] for y in years],
    color="#497044",
    lw=1.7,
    ls=":",
    marker="^",
    markersize=4.4,
    label="AR(1)",
)
ax.fill_between(
    years,
    low,
    high,
    color="#d3e8f1",
    linewidth=0,
    label="BeforeIT 10–90%",
    zorder=1,
)
ax.legend(
    frameon=False,
    ncol=4,
    loc="lower center",
    bbox_to_anchor=(0.5, 1.0),
    fontsize=9.1,
    handletextpad=0.47,
    columnspacing=1.22,
    handlelength=1.85,
    borderaxespad=0.22,
)
fig.subplots_adjust(left=0.106, right=0.993, top=0.86, bottom=0.19)
fig.savefig(here / "italy_unemployment.png", dpi=220)
fig.savefig(here / "italy_unemployment.pdf", metadata={"CreationDate": None})
