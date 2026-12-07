"""Compare Gain18 on the F07 speed plateau, using the matched closed-loop MAT files."""
from pathlib import Path

import matplotlib
import numpy as np
from scipy.io import loadmat

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter, MaxNLocator

ROOT = Path(__file__).resolve().parents[4]
IMAGE = ROOT / "docs/img/control_fixes/f07_gain_ff_trial/gain18_15.png"
FIELDS = ["t", "wcmd", "qext", "iqref", "iq", "idref", "bq"]
ROWS = [("iqref", "Задание q, А"), ("iq", "Ток q, А"),
        ("idref", "Задание d, А"), ("bq", "Бюджет q, В")]
WINDOWS = [
    (.547, .605, "Первый положительный фронт"),
    (.880, .925, "Рост отрицательного запроса"),
    (1.430, 1.595, "Возврат к положительному q"),
]
CASES = [
    ("lqp20", 1.5, "Lq +20 %, Gain18 = 1,5", "#236184", "-", 2.1),
    ("lqp20", 0, "Lq +20 %, Gain18 = 0", "#ae5428", (0, (4, 4)), 1.5),
    ("nom", 1.5, "Номинал, Gain18 = 1,5", "#4f635c", (0, (1.2, 2.1)), 1.7),
]


def load_case(fault, gain):
    folder = "gain18_q_20261120" if gain else "f07_gain_ff_trial"
    suffix = "__g18_1p5" if gain else ""
    filename = f"T3_w450_F07_cc_440_{fault}__k15000_f050{suffix}.mat"
    return loadmat(ROOT / "tmp" / folder / "results" / filename,
                   variable_names=FIELDS, squeeze_me=True)


def main():
    signals = [load_case(fault, gain) for fault, gain, *_ in CASES]
    t = signals[0]["t"]
    for run in signals[1:]:
        for key in ("t", "wcmd", "qext"):
            np.testing.assert_array_equal(run[key], signals[0][key])

    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10,
                         "axes.spines.top": False, "axes.spines.right": False,
                         "axes.edgecolor": "#c1c7c9"})
    fig, axes = plt.subplots(len(ROWS), len(WINDOWS), figsize=(13, 7.8), sharex="col")
    fig.subplots_adjust(left=.085, right=.982, top=.80, bottom=.075, wspace=.21, hspace=.23)
    fig.suptitle("Влияние Gain18 на ограничение и отработку q", x=.085, y=.985,
                 ha="left", fontsize=19, weight="bold")
    fig.text(.085, .916, "F07   ·   450 рад/с   ·   440 В   ·   Kψ = 15 000   ·   FF = 0,5   ·   оценщики отключены")
    handles = [Line2D([], [], color=color, ls=style, lw=width, label=label)
               for _, _, label, color, style, width in CASES]
    fig.legend(handles=handles, loc="upper left", bbox_to_anchor=(.078, .899), ncol=3,
               frameon=False, columnspacing=3)

    for col, (start, end, title) in enumerate(WINDOWS):
        mask = (t >= start) & (t <= end)
        for row, (key, label) in enumerate(ROWS):
            ax = axes[row, col]
            for case, run in zip(CASES, signals):
                _, _, _, color, style, width = case
                ax.plot(t[mask], run[key][mask], color=color, linestyle=style, linewidth=width)
            ax.grid(axis="y", color="#d9dddf", lw=.65)
            ax.tick_params(length=3, color="#a2afb4")
            ax.set_xlim(start, end)
            ax.xaxis.set_major_locator(MaxNLocator(nbins=4))
            ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}".replace(".", ",")))
            if col == 0:
                ax.set_ylabel(label)
            if row == 0:
                ax.set_title(title, fontsize=12, pad=12, weight="bold")
        axes[-1, col].set_xlabel("Время, с")
    fig.savefig(IMAGE, dpi=155, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    main()
