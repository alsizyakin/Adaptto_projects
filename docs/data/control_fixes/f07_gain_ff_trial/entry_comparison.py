"""Oscillograms of the two F07 field-weakening entries under identical inputs."""

from pathlib import Path

import matplotlib
import numpy as np
from scipy.io import loadmat

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter


ROOT = Path(__file__).resolve().parents[4]
TRIAL = ROOT / "tmp/f07_gain_ff_trial/results"
ARCHIVE = ROOT / "tmp/qs_validation_20261119/results"
IMAGE = ROOT / "docs/img/control_fixes/f07_gain_ff_trial/entry_comparison.png"
SETTINGS = [
    ("k10000_f000", "10 000, FF = 0", "#b44934", "-", 2.4),
    ("k15000_f000", "15 000, FF = 0", "#195590", "--", 2.0),
    ("k10000_f100", "10 000, FF = 1", "#17755e", (0, (1.4, 2.3)), 2.5),
]
CASES = [
    ("T3_acc_neg_F07_cc_440_nom", 1.500, 1.507, 1.500,
     "Номинальная машина", "Запрос q = −210 А, ускорение 5 920 рад/с²"),
    ("T3_w450_F07_cc_440_ich_high", .185, .2073, .100,
     "Машина с высоким характеристическим током",
     "Ψ +20 %, Ld −20 %, запрос q = 0 А, ускорение 2 080 рад/с²"),
]


def get_window(base, setting, start, end):
    path = TRIAL / f"{base}__{setting}.mat"
    if not path.is_file() and setting == "k10000_f000":
        path = ARCHIVE / f"{base}.mat"
    names = ["t", "iphys", "idref", "iqref", "iq", "nPeakTime", "peakI", "w"]
    data = loadmat(path, variable_names=names, squeeze_me=True)
    mask = (data["t"] >= start-1e-10) & (data["t"] <= end+1e-10)
    return {k: data[k][mask] if np.ndim(data[k]) else data[k] for k in names}


def main():
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11,
                         "axes.spines.right": False, "axes.spines.top": False,
                         "axes.spines.left": False, "axes.edgecolor": "#aeb5ba"})
    fig, axs = plt.subplots(3, 2, figsize=(13, 8.8), sharex="col",
                            gridspec_kw={"height_ratios": [1.18, 1, 1]})
    fig.subplots_adjust(top=.795, bottom=.085, left=.09, right=.975,
                        wspace=.19, hspace=.23)
    fig.suptitle("Вход F07 в ослабление поля", x=.09, y=.987, ha="left",
                 fontsize=21, weight="bold")
    legend = [Line2D([], [], color=c, lw=lw, ls=ls, label="Kψ = "+label)
              for _, label, c, ls, lw in SETTINGS]
    fig.legend(handles=legend, loc="upper left", bbox_to_anchor=(.085,.942),
               frameon=False, ncol=3, handlelength=3.3, columnspacing=2.5)

    for col, (base, start, end, origin, heading, sub) in enumerate(CASES):
        upper = axs[0, col]
        upper.set_title(heading, loc="left", fontsize=13, weight="bold", pad=34)
        upper.text(0,1.105,sub,transform=upper.transAxes,fontsize=10,color="#40505b")
        for setting, _, color, line, width in SETTINGS:
            d = get_window(base, setting, start, end)
            elapsed = (d["t"]-origin)*1e3
            for ax, values in zip(axs[:, col],
                                  (d["iphys"], d["idref"], d["iq"]-d["iqref"])):
                ax.plot(elapsed,values,color=color,ls=line,lw=width)
        upper.axhline(420,color="#65727c",lw=1,ls=(0,(5,5)),zorder=0)
        upper.text(.02,440,"420 А",transform=upper.get_yaxis_transform(),
                   fontsize=9,color="#54616b")
        upper.set_ylim(-25,1075)
        upper.set_yticks((0,200,400,600,800,1000))
        # Time and value of the actual peak on the native physical sampling grid.
        ref = get_window(base, "k10000_f000", start, end)
        peak_time = ref["nPeakTime"]
        peak_w = np.interp(peak_time,ref["t"],ref["w"])
        peak_x, peak_y = (peak_time-origin)*1e3, ref["peakI"]
        label = f"{peak_y:.0f} А при {peak_w:.0f} рад/с"
        if col == 1:
            full_ff = get_window(base, "k10000_f100", start, end)
            assert start <= full_ff["nPeakTime"] <= end
            label = f"{peak_y:.0f} А / {full_ff['peakI']:.0f} А при {peak_w:.0f} рад/с"
        upper.annotate(label,xy=(peak_x,peak_y),xytext=(-15,12 if col==0 else -2),
                       textcoords="offset points",ha="right",va="bottom",color="#303940",
                       fontsize=10,arrowprops={"arrowstyle":"-", "color":"#67747c"})
        axs[1,col].set_ylim((-175,-105) if col==0 else (-95,8))
        axs[2,col].set_ylim(-735,145)
        axs[2,col].set_yticks((-600,-400,-200,0))
        if col == 1:
            axs[2,col].set_xticks((85, 90, 95, 100, 105))
        axs[2,col].set_xlabel("Время от начала разгона, мс",labelpad=6)
        for ax in axs[:,col]:
            ax.set_axisbelow(True)
            ax.grid(axis="y",color="#e1e5e8",lw=.8)
            ax.tick_params(axis="both",length=3,color="#aeb5ba")
            ax.set_xlim((start-origin)*1e3,(end-origin)*1e3)
            ax.yaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x:g}".replace("-","−")))

    for ax, name in zip(axs[:,0],("Модуль тока, А", "Задание d, А", "Ошибка q, А\n(ток − задание)")):
        ax.set_ylabel(name,labelpad=7)
    IMAGE.parent.mkdir(exist_ok=True,parents=True)
    fig.savefig(IMAGE,dpi=155,facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    main()
