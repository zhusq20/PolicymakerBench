"""Illustrate price responses using only the controlled Julia example."""

from pathlib import Path

import matplotlib as mpl
import matplotlib.pyplot as plt
import pandas as pd

HERE = Path(__file__).resolve().parent


def plot():
    df = pd.read_csv(HERE.parent / "results/example.csv")
    mpl.rcParams.update(
        {
            "font.size": 9,
            "axes.labelsize": 9.5,
            "pdf.fonttype": 42,
            "axes.linewidth": 0.7,
        }
    )
    fig, axes = plt.subplots(1, 2, figsize=(7.05, 2.72))
    fig.subplots_adjust(left=0.103, bottom=0.19, right=0.978, top=0.827, wspace=0.37)
    styles = [
        ("price_low", "#A7441B", "o", "-"),
        ("price_high", "#116685", "s", "--"),
    ]
    for mode, color, marker, line in styles:
        d = df[df["mode"] == mode].sort_values("month")
        assert d.month.tolist() == list(range(13))
        increase = d.orders.iloc[-1] / d.orders.iloc[0] - 1
        for ax, y in zip(axes, (d.staff, d.hours * 100)):
            ax.plot(
                d.month,
                y,
                color=color,
                marker=marker,
                markersize=3.8,
                linestyle=line,
                linewidth=1.65,
                label=f"Orders +{increase:.1%}",
            )
    for ax in axes:
        ax.set(xlabel="Months since installation", xlim=(-0.35, 12.35))
        ax.set_xticks(range(0, 13, 2))
        ax.set_axisbelow(True)
        ax.grid(axis="y", color="#D7DDE1", linewidth=0.6)
        ax.spines[["top", "right"]].set_visible(False)
        ax.tick_params(length=3)
    axes[0].set(ylabel="Employees (people)", ylim=(85, 111))
    axes[0].set_yticks(range(85, 111, 5))
    axes[1].set(ylabel="Hours per worker (index)", ylim=(83, 114))
    axes[1].set_yticks(range(85, 111, 5))
    fig.legend(
        *axes[0].get_legend_handles_labels(),
        loc="upper center",
        ncol=2,
        frameon=False,
        handlelength=3.2,
        columnspacing=3,
    )
    fig.savefig(HERE / "response.pdf", metadata={"CreationDate": None})
    fig.savefig(HERE / "response.png", dpi=220)
    plt.close(fig)


if __name__ == "__main__":
    plot()
