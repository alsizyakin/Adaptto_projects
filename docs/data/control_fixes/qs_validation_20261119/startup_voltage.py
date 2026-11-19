"""Compare the first 10 ms of the saved F06 E/E profile with terminal voltage recording.

In MATLAB pass startup_manifest.json to run_validation('F06','^probe','Startup', manifestPath).
After the two full T0 traces and their short repeats are present, run this script.
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.io import loadmat

ROOT = Path(__file__).resolve().parents[4]
DATA = Path(__file__).parent
WORK = ROOT / "tmp/qs_validation_20261119/results"
FIGURES = ROOT / "docs/img/control_fixes/qs_validation_20261119"
SIGNALS = ["t", "qext", "iqref", "id", "iq", "iphys", "umag", "umax", "uterm",
           "da", "db", "dc", "pwmflag", "dutyviolation", "uq", "rawq", "limitedq", "qcomp"]
COLORS = ["#2C67A0", "#B34819"]
LABELS = ["Эталон, параметры точные", "Ошибки Ψ, Ld, Lq −20%, Rs +30%"]


def read_curves():
    payload, metrics = {}, {}
    for case in ("nom", "saved"):
        name = "T0_saved_F06_ee_440_" + case
        x = loadmat(WORK / ("probe_" + name + ".mat"), simplify_cells=True)
        base = loadmat(WORK / (name + ".mat"), simplify_cells=True, variable_names=SIGNALS)
        t = x["t"]
        assert len(t) == 1001 and abs(t[-1] - 0.01) < 1e-10
        checked = [k for k in SIGNALS if k in base]
        for key in checked:
            assert np.max(np.abs(x[key] - base[key][:len(t)])) < 3e-3, key
        payload[case] = {k: x[k] for k in SIGNALS}
        peak = int(np.argmax(x["umag"]))
        exceeded = x["umag"] > x["umax"] + 1
        metrics[case] = {
            "checked_against_4s": checked,
            "peak_Ucmd_V": float(x["umag"][peak]), "t_peak_Ucmd_s": float(t[peak]),
            "Uq_at_peak_V": float(x["uq"][peak]),
            "PIq_raw_at_peak_V": float(x["rawq"][peak]), "PIq_limited_at_peak_V": float(x["limitedq"][peak]),
            "q_comp_at_peak_V": float(x["qcomp"][peak]), "iqref_at_peak_A": float(x["iqref"][peak]),
            "peak_Uterminal_full_grid_V": float(x["nativePeakUTerm"]),
            "peak_I_full_grid_A": float(x["peakI"]), "t_peak_I_s": float(x["nPeakTime"]),
            "I_at_1ms_A": float(x["iphys"][np.searchsorted(t, .001)]),
            "last_t_Ucmd_above_Umax_plus_1V_s": float(t[exceeded][-1]),
            "duration_Ucmd_above_Umax_plus_1V_s": float(np.sum(np.diff(t)*exceeded[:-1])),
            "duty_min": float(np.min([x[k].min() for k in ("da", "db", "dc")])),
            "duty_max": float(np.max([x[k].max() for k in ("da", "db", "dc")])),
            "peak_SVPWM_duty_violation": float(np.max(x["dutyviolation"])),
            "peak_SVPWM_overmod_flag": float(np.max(x["pwmflag"])),
        }
    return payload, metrics


def main():
    curves, summary = read_curves()
    np.savez_compressed(DATA / "startup_voltage.npz", **{
        case + "_" + key: signal for case, data in curves.items() for key, signal in data.items()})
    (DATA / "startup_voltage.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    fig, axes = plt.subplots(4, 1, figsize=(9.2, 8.8), sharex=True, layout="constrained")
    for idx, (case, x) in enumerate(curves.items()):
        t = x["t"] * 1000
        style = ("-", "--")[idx]
        for ax, key in zip(axes, ("iqref", "umag", "uterm", "iphys")):
            ax.plot(t, x[key], color=COLORS[idx], linestyle=style, lw=1.8,
                    label=LABELS[idx], drawstyle="steps-post")
    axes[0].plot(curves["nom"]["t"]*1000, curves["nom"]["qext"], color=".32", lw=1.1, ls=":", label="Внешний запрос q, общий")
    axes[1].axhline(curves["nom"]["umax"][0], color=".35", lw=1, ls=":", label="Предел dq, 248,95 В")
    axes[1].legend(handles=[axes[1].lines[-1]], loc="upper right", fontsize=9)
    axes[2].axhline(440*.99/np.sqrt(3), color=".35", lw=1, ls=":", label="Предел ШИМ, 251,49 В")
    axes[2].set_ylim(0, 286)
    axes[2].legend(handles=[axes[2].lines[-1]], loc="upper right", fontsize=9)
    axes[3].axhline(420, color=".35", lw=1, ls=":")
    axes[0].legend(loc="lower left", fontsize=9)
    axes[0].set_title("F06, пуск T0 при нулевой скорости, E/E, шина 440 В")
    for ax, ylabel in zip(axes, ("Задание q, А", "Команда |u dq|, В", "На клеммах |u|, В", "Ток |i|, А")):
        ax.set_ylabel(ylabel)
        ax.grid(alpha=.22)
    axes[0].set_xlim(0, 1.5)
    axes[3].set_xlabel("Время от пуска, мс")
    FIGURES.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGURES / "startup_voltage.png", dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    main()
