"""Plot the stationary F07 dq envelope and the measured plateaus in the Lq +20% trial."""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.io import loadmat

ROOT = Path(__file__).resolve().parents[4]
CASE = "T3_w450_F07_cc_440_lqp20__k15000_f050"
RESULT = ROOT / "tmp/f07_gain_ff_trial/results" / (CASE + ".mat")
IMAGE = ROOT / "docs/img/control_fixes/f07_gain_ff_trial/q_geometry.png"

NOMINAL = "#52778d"
TRUE = "#0d6d67"
REQUEST = "#8c426b"
POINT = "#bd541f"
CIRCLE = "#535d66"


def mean_at(run, field, time):
    window = np.abs(run["t"] - time) <= .008
    return float(np.mean(run[field][window], dtype=np.float64))


def motor_matrix(rs, ld, lq, omega):
    return np.array([[rs, -omega * lq], [omega * ld, rs]])


def main():
    fields = "configJSON caseJSON t w id iq idref iqref umax".split()
    run = loadmat(RESULT, simplify_cells=True, variable_names=fields)
    cfg, test = (json.loads(run[k]) for k in ("configJSON", "caseJSON"))
    assert test["errors"] == [0, 0, .2, 0] and test["estimates"] == [0, 0]
    assert test["Kpsi"] == 15000 and test["ffGain"] == .5
    early, late = .79, 3.08
    w = mean_at(run, "w", late)
    omega = cfg["PolePairs"] * w
    u = mean_at(run, "umax", late)
    assert abs(w - 450) < .005 and abs(mean_at(run, "w", early) - w) < .005
    params = [cfg[k] for k in ("Rs", "Ld", "Lq")]
    stat = motor_matrix(*params, omega)
    actual = motor_matrix(params[0], params[1], params[2] * 1.2, omega)
    emf = np.array([0., omega * cfg["Psi"]])
    pha = np.linspace(0, 2 * np.pi, 1601)
    unit = np.stack((np.cos(pha), np.sin(pha)))
    ellipses = [np.linalg.solve(a, u * unit - emf[:, None]) for a in (stat, actual)]
    circle = cfg["Is_max"] * unit
    bounds = []
    for a in (stat, actual):
        qrow = np.linalg.inv(a)[1]
        bounds.append(-qrow @ emf + u * np.linalg.norm(qrow) * np.array([-1., 1.]))

    pos = tuple(mean_at(run, k, early) for k in ("id", "iq"))
    neg = tuple(mean_at(run, k, late) for k in ("id", "iq"))
    final_ref = tuple(mean_at(run, k, late) for k in ("idref", "iqref"))
    cap = final_ref[1]
    assert abs(cap - mean_at(run, "iqref", early)) < .01 and abs(final_ref[0]) < .01
    assert abs(pos[1] - bounds[1][1]) < .1 and abs(neg[1] - bounds[1][0]) < .1

    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10,
                         "axes.spines.top": False, "axes.spines.right": False,
                         "axes.spines.left": False, "axes.edgecolor": "#aab6bb"})
    fig = plt.figure(figsize=(12.3, 6.35))
    grid = fig.add_gridspec(2, 2, width_ratios=(1.13, 1), hspace=.66, wspace=.25,
                            left=.075, right=.975, top=.815, bottom=.17)
    full = fig.add_subplot(grid[:, 0])
    upper, lower = (fig.add_subplot(grid[i, 1]) for i in range(2))
    fig.suptitle("Допустимый ток q при 450 рад/с", x=.065, y=.985, ha="left",
                 fontsize=20, weight="bold")
    fig.text(.065, .89, "F07, шина 440 В, эллипсы при |u| = 248,95 В.   "
             "Kψ = 15 000, FF = 0,5, оценщики отключены.",
             fontsize=11, color="#334e5c")
    for ax in (full, upper, lower):
        ax.grid(color="#e0e6e9", lw=.75)
        ax.set_axisbelow(True)
        ring, = ax.plot(*circle, color=CIRCLE, lw=1.15, label="Предел тока 420 А")
        nom, = ax.plot(*ellipses[0], color=NOMINAL, ls=(0, (5, 3)), lw=1.7,
                       label="Номинальная машина")
        true, = ax.plot(*ellipses[1], color=TRUE, lw=2.1, label="Машина с Lq +20 %")
        for lim in (cap, -cap):
            limit = ax.axhline(lim, color=REQUEST, ls=(0, (2, 3)), lw=1.3,
                               label="Ограничитель q, ±159,85 А")
        for pair in (pos, neg):
            ax.scatter(*pair, color=POINT, s=58, edgecolors="white", linewidth=.9, zorder=5)
        ax.set_ylabel("q, А")
        ax.tick_params(length=3, color="#aab6bb")
    full.scatter(*final_ref, marker="D", facecolors="white", edgecolors=REQUEST,
                 lw=1.8, s=58, zorder=6)
    full.annotate("Конечное задание\n(0; +159,85) А", xy=final_ref, xytext=(68, 235),
                  fontsize=10, color=REQUEST, arrowprops={"arrowstyle": "-", "color": REQUEST})
    full.set(xlim=(-520, 450), ylim=(-445, 445), xlabel="d, А")
    full.set_aspect("equal")
    for ax, name in ((full, "Область токов"), (upper, "Первая положительная полка"),
                     (lower, "Последняя полка, задание +159,85 А")):
        ax.set_title(name, fontsize=12, loc="left", weight="bold", pad=8)
    upper.set(xlim=(-385, -265), ylim=(115, 174))
    lower.set(xlim=(-385, -265), ylim=(-179, -119), xlabel="d, А")
    for ax, xy, text_xy in ((upper, pos, (-322, 119)), (lower, neg, (-318, -130))):
        value = f"{xy[1]:+.2f}".replace(".", ",").replace("-", "−")
        ax.annotate("Измерено "+value+" А", xy=xy, xytext=text_xy, fontsize=10,
                    color=POINT, arrowprops={"arrowstyle": "-", "color": POINT})
    upper.text(-382, 163.4, "Задание +159,85 А", color=REQUEST, fontsize=9)
    lower.text(-382, -157.3, "Предел −159,85 А", color=REQUEST, fontsize=9)
    fig.legend(handles=[ring, nom, true, limit], ncol=4, loc="lower center",
               bbox_to_anchor=(.5, .025), frameon=False, handlelength=3.0, columnspacing=2)
    fig.savefig(IMAGE, dpi=155, facecolor="white")
    plt.close(fig)
    print("Nominal and actual [q_min, q_max] (A):", bounds)
    print("Measured (d,q), target (d,q) (A):", pos, neg, final_ref)


if __name__ == "__main__":
    main()
