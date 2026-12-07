"""Overlay the nominal and Lq +20% F07 runs through the onset of the q-axis lock."""
from pathlib import Path

import matplotlib
import numpy as np
from scipy.io import loadmat

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter, MaxNLocator

ROOT = Path(__file__).resolve().parents[4]
RESULTS = ROOT / "tmp/f07_gain_ff_trial/results"
IMAGE = ROOT / "docs/img/control_fixes/f07_gain_ff_trial/q_mechanism_trace.png"
FIELDS = ["t", "wcmd", "qext", "iqref", "iq", "idref", "id", "ud", "bq"]
WINDOWS = [
    (.530, .605, "Рост положительного q"),
    (.805, .940, "Первый переход через ноль"),
    (1.40, 1.65, "Возврат запроса к положительному q"),
]


def read_case(fault):
    name = f"T3_w450_F07_cc_440_{fault}__k15000_f050.mat"
    return loadmat(RESULTS / name, variable_names=FIELDS, squeeze_me=True)


def main():
    actual = read_case("lqp20")
    nominal = read_case("nom")
    for key in ("t", "wcmd", "qext"):
        np.testing.assert_array_equal(actual[key], nominal[key])
    t = actual["t"]
    # Last sample with at least 0.1 V left for the q regulator.
    start_lock = t[np.flatnonzero(actual["bq"] >= .1)[-1] + 1]
    assert .89508 < start_lock < .89510
    styles = {
        "actual": dict(c="#165c88", lw=1.7),
        "nominal": dict(c="#727879", lw=1.3, ls=(0, (4, 2))),
        "reference": dict(c="#b84a16", lw=1.5, ls=(0, (1.2, 1.5))),
    }
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10,
                         "axes.spines.right": False, "axes.spines.top": False,
                         "axes.spines.left": False, "axes.edgecolor": "#aab5ba"})
    fig, axes = plt.subplots(4, 3, figsize=(14, 8), sharex="col")
    fig.subplots_adjust(left=.083, right=.985, top=.82, bottom=.074,
                        hspace=.22, wspace=.20)
    fig.suptitle("Как ось q теряет напряжение при ошибке индуктивности",
                 x=.083, y=.987, ha="left", fontsize=19, weight="bold")
    fig.text(.083, .923, "F07   ·   450 рад/с   ·   440 В   ·   Kψ = 15 000   ·   FF = 0,5   ·   оценщики отключены")
    labels = [("actual", "Машина с Lq +20 %"), ("reference", "Конечное задание тока при Lq +20 %"),
              ("nominal", "Номинальная машина")]
    handles = [Line2D([], [], label=label, **styles[key]) for key, label in labels]
    fig.legend(handles=handles, loc="upper left", bbox_to_anchor=(.077, .91),
               ncol=3, frameon=False, columnspacing=2)

    for col, (start, end, title) in enumerate(WINDOWS):
        mask = (t >= start - 1e-10) & (t <= end + 1e-10)
        x = t[mask]
        axes[0, col].set_title(title, fontsize=12, pad=10, weight="bold")
        for row, field in enumerate(("iq", "id", "ud", "bq")):
            ax = axes[row, col]
            ax.plot(x, nominal[field][mask], **styles["nominal"], zorder=1)
            ax.plot(x, actual[field][mask], **styles["actual"], zorder=2)
            if field in ("iq", "id"):
                ax.plot(x, actual[field + "ref"][mask], **styles["reference"], zorder=3)
            if col == 1:
                ax.axvline(start_lock, color="#7e594a", ls=(0, (2, 3)), lw=.9)
            ax.set_xlim(start, end)
            ax.grid(axis="y", c="#d5dce0", lw=.65)
            ax.tick_params(length=3, color="#aab5ba")
            ax.xaxis.set_major_locator(MaxNLocator(nbins=5))
            ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.3f}".rstrip("0").replace(".", ",")))
        axes[0, col].set_ylim((-12, 182) if col == 0 else (-184, 188))
        axes[1, col].set_ylim(-376, 24)
        axes[2, col].set_ylim(-280, 280)
        axes[3, col].set_ylim(-20, 275)
        axes[-1, col].set_xlabel("Время, с")
    axes[3, 1].annotate("0,89509 с", xy=(start_lock, 3), xytext=(.910, 128),
                        fontsize=9, color="#62473d", ha="center",
                        arrowprops=dict(arrowstyle="-", color="#7e594a", lw=.85))
    for ax, label in zip(axes[:, 0], ("Ток q, А", "Ток d, А", "Команда $u_d$, В", "Остаток $B_q$, В")):
        ax.set_ylabel(label, fontsize=11)
    IMAGE.parent.mkdir(exist_ok=True, parents=True)
    fig.savefig(IMAGE, dpi=150, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    main()
