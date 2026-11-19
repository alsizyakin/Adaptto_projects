"""Статические сечения характеристик ошибки ОП на положительной скорости."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np


ROOT = Path(__file__).resolve().parents[4]
FIGURE = ROOT / "docs/img/control_fixes/qs_review_20261118/branch_error_laws.png"
UFW = 440 * .95 / np.sqrt(3)
UMAX = 440 * .98 / np.sqrt(3)
BLUE, ORANGE, GREY = "#184c79", "#b95219", "#5c6671"


def number(value, precision=2):
    return f"{value:.{precision}f}".replace(".", ",")


def setup(ax):
    ax.axhline(0, lw=.8, color="#64717b")
    ax.axvline(0, lw=.8, color="#64717b")
    ax.grid(color="#d8dfe4", lw=.65)
    ax.set_axisbelow(True)
    ax.set_xlabel("Напряжение q, В")
    ax.set_ylabel("Ошибка, В")
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)


def original(ax):
    ud = 240.0
    x = np.linspace(0, 6, 240)
    radius = np.hypot(ud, x)
    # На нуле sign=0, поэтому отдельно показываем две односторонние границы.
    left = UFW + radius
    right = UFW - radius
    ax.plot(-x, left, color=BLUE, lw=2.5)
    ax.plot(x, right, color=BLUE, lw=2.5)
    ax.plot(-x, np.clip(left, -UFW, UFW), color=ORANGE, lw=2.2, ls="--")
    ax.plot(x, np.clip(right, -UFW, UFW), color=ORANGE, lw=2.2, ls="--")
    ax.scatter([0, 0], [left[0], right[0]], s=42, edgecolor=BLUE,
               facecolor="white", zorder=5)
    ax.scatter(0, UFW, s=40, color=GREY, zorder=6)
    ax.annotate("sign(0) = 0", (0, UFW), xytext=(8, 6), textcoords="offset points",
                fontsize=9, color=GREY)
    ax.set_title("Исходная F06 при |Ud| = 240 В", loc="left", fontweight="bold")
    ax.set_xlim(-6, 6)
    ax.set_ylim(-35, 545)
    ax.set_yticks([0, 120, 240, 360, 480])
    ax.text(-5.7, 505, "До нормировки", color=BLUE, fontsize=9)
    ax.text(-5.7, 273, "После отсечки, в пересчёте на В", color=ORANGE, fontsize=9)
    setup(ax)


def candidates(ax, ud):
    # Графики продолжены за физическую границу, чтобы показать наклоны.
    physical = np.sqrt(max(UMAX**2 - ud**2, .001))
    target = np.sqrt(max(UFW**2 - ud**2, 0))
    limit = max(1.07 * physical, 9)
    q = np.linspace(-limit, limit, 2401)
    radial = UFW - np.hypot(ud, q)
    f06 = np.maximum(radial, -q)
    f07 = target - q
    for left, right in ((-limit, -physical), (physical, limit)):
        ax.axvspan(left, right, color="#e8eaed", zorder=-3)
    ax.plot(q, f06, color=BLUE, lw=2.6)
    ax.plot(q, f07, color=ORANGE, lw=2.0, ls=(0, (5, 3)))
    ax.scatter(target, 0, s=38, edgecolor="#233342", facecolor="white", zorder=5)
    assert abs(max(UFW - np.hypot(ud, target), -target)) < 1e-10
    ax.set_title(f"|Ud| = {number(ud, 1).removesuffix(',0')} В"
                 f"     ·     доступно |Uq| ≤ {number(physical)} В",
                 loc="left", fontweight="bold", fontsize=12)
    ax.set_xlim(-limit, limit)
    setup(ax)


def main():
    fig, axes = plt.subplots(2, 2, figsize=(11.9, 7.1))
    fig.subplots_adjust(left=.075, right=.98, top=.79, bottom=.12, hspace=.54, wspace=.21)
    fig.suptitle("Как ветвь напряжения меняет вход интегратора ОП",
                 fontsize=16, y=.976, fontweight="bold")
    fig.text(.5, .914, "Статические характеристики при положительной скорости."
             f" Цель {number(UFW)} В, предел вектора {number(UMAX)} В.",
             ha="center", fontsize=11)
    legends = [Line2D([0], [0], color=BLUE, lw=2.6,
                      label="F06   max(Ufw − |U|, −Uq)"),
               Line2D([0], [0], color=ORANGE, lw=2, ls=(0, (5, 3)),
                      label="F07   √max(Ufw² − Ud², 0) − Uq")]
    fig.legend(handles=legends, loc="upper center", bbox_to_anchor=(.5, .89),
               ncol=2, frameon=False, fontsize=10)
    original(axes[0, 0])
    for ax, ud in zip((axes[0, 1], axes[1, 0], axes[1, 1]), (180., 240., 248.9)):
        candidates(ax, ud)
    fig.text(.5, .026, "Серые области выходят за предел вектора. Кружок на уровне нулевой ошибки отмечает общий корень двух новых законов.",
             ha="center", fontsize=9.5, color=GREY)
    FIGURE.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGURE, dpi=155, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    main()
