"""Draw the reported Ponsse sequence with event windows at source precision."""

from pathlib import Path
import matplotlib.pyplot as plt
import matplotlib as mpl
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent


def render():
    p = pd.read_csv(HERE.parent / "results/panel.csv")
    p = p[(p.firm == "Ponsse") & p.quarter.between("2007Q1", "2010Q4")]
    t = np.arange(len(p))
    assert len(p) == 16
    mpl.rcParams.update({"pdf.fonttype": 42, "font.size": 9.2, "axes.linewidth": 0.7})
    fig, ax = plt.subplots(2, 1, figsize=(7.05, 4.15), sharex=True)
    fig.subplots_adjust(top=0.796, left=0.12, right=0.967, hspace=0.135, bottom=0.147)
    for a in ax:
        a.set_axisbelow(True)
        a.grid(axis="y", color="#d9dfe4", lw=0.6)
        a.spines[["top", "right"]].set_visible(False)
        a.set_xlim(-0.52, 15.52)
        a.tick_params(length=3)
    for a in ax:
        marks = [
            a.axvspan(i - 0.5, i + 0.5, facecolor=c, label=tag, lw=0, zorder=0)
            for i, c, tag in [
                (4, "#cee5f5", "Welding robot installation"),
                (8, "#f9dac7", "Dismissals"),
                (13, "#d1ead7", "Hiring resumes"),
            ]
        ]
    ln = ax[0].plot(
        t,
        p.intake,
        "o-",
        color="#134c75",
        linewidth=1.65,
        ms=3.6,
        label="Orders received",
    )
    # The definition changes at 2009Q4. Leave the connecting segment out.
    for sl in [slice(0, 11), slice(11, None)]:
        book = ax[0].plot(
            t[sl],
            p.backlog.iloc[sl],
            "s--",
            color="#aa5108",
            lw=1.65,
            ms=3.4,
            label="Order backlog",
        )
    n = ax[1].plot(
        t, p.staff, "o-", color="#275a49", lw=1.8, ms=3.6, label="Quarter-end staff"
    )
    ax[0].set(ylabel="Orders (EUR million)", ylim=(0, 136), yticks=[0, 30, 60, 90, 120])
    ax[1].set(
        ylabel="Employees (people)",
        ylim=(740, 1140),
        yticks=[800, 900, 1000, 1100],
        xlabel="Calendar quarter",
    )
    ax[1].set_xticks(t[::2], [s.replace("Q", " Q") for s in p.quarter.iloc[::2]])
    ax[1].tick_params(axis="x", labelsize=8.7)
    for y, handles in [(1.0, ln + book + n), (0.92, marks)]:
        fig.legend(
            handles=handles,
            ncol=3,
            frameon=False,
            bbox_to_anchor=(0.53, y),
            loc="upper center",
            columnspacing=1.6,
            handletextpad=0.65,
            handlelength=2.5,
        )
    fig.savefig(HERE / "ponsse.pdf", metadata={"CreationDate": None})
    fig.savefig(HERE / "ponsse.png", dpi=192)
    plt.close(fig)


if __name__ == "__main__":
    render()
