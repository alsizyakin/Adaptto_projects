"""Сопоставление трёх сценариев F06. --plot-only использует компактный архив."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.io import loadmat

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
WORK = ROOT / "tmp/qs_sticking_20261118"
FIG = ROOT / "docs/img/control_fixes/qs_sticking_20261118/scenario_comparison.png"
CASES = {"F06": "Фронты 4200 А/с", "slow_q": "Фронты 2100 А/с", "hold": "Удержание +420 А"}
WINDOW = (2.05, 3.02)
BIN = 0.00025


def compact_case(case):
    folder = WORK / case
    cfg = json.loads((folder/"config.json").read_text())
    s = loadmat(folder/"raw_work.mat", simplify_cells=True)["data"]
    t = s["ref"]["t"]
    assert t[-1] == 4.0 and s["torque"]["t"][-1] == 4.0
    assert np.array_equal(t, s["iq"]["t"])
    mask = (t >= WINDOW[0]) & (t < WINDOW[1])
    dref, qref = s["ref"]["y"][mask].T
    t = t[mask]
    p = cfg["PolePairs"]
    psi = cfg["Psi"]*(1+cfg["deltaPsi"])
    ld = cfg["Ld"]*(1+cfg["deltaLd"])
    lq = cfg["Lq"]*(1+cfg["deltaLq"])
    target = 1.5*p*(psi+(ld-lq)*dref)*qref
    torque = np.interp(t,s["torque"]["t"],s["torque"]["y"])
    ext = s["extq"] if case == "F06" else s["external_q"]
    ext_idx = np.searchsorted(ext["t"], t, side="right")-1
    signals = {"outer":ext["y"][ext_idx], "qref":qref, "q":s["iq"]["y"][mask],
               "torque":torque, "target":target, "error":torque-target}
    n = round(BIN/cfg["FocDiscrTime"])
    count = len(t)//n*n
    out = {"t":t[:count].reshape(-1,n).mean(axis=1)}
    for name, values in signals.items():
        bins = values[:count].reshape(-1,n)
        assert np.all(np.isfinite(bins))
        out[name] = np.array([bins.mean(axis=1),bins.min(axis=1),bins.max(axis=1)],dtype="float32")
    return {f"{case}_{key}":value for key,value in out.items()}


def plot(archive):
    fig, rows = plt.subplots(3,3,sharex=True,sharey="row",figsize=(13.5,7.4))
    fig.subplots_adjust(left=.069, right=.988, top=.82, bottom=.115,
                        wspace=.085,hspace=.16)
    blue="#225386"
    rust="#be492b"
    gray="#5b676a"
    color = {"outer":gray, "qref":rust, "q":blue, "target":rust,
             "torque":blue, "error":blue}
    style = {"outer":":", "qref":"--", "q":"-", "target":"--", "torque":"-", "error":"-"}
    keys = [("outer","q","qref"),("torque","target"),("error",)]
    for col, (case, title) in enumerate(CASES.items()):
        t=archive[f"{case}_t"]
        for row, series in enumerate(keys):
            ax=rows[row,col]
            for name in series:
                y,lo,hi=archive[f"{case}_{name}"]
                ax.fill_between(t,lo,hi,color=color[name],lw=0,alpha=.13)
                ax.plot(t,y,c=color[name],ls=style[name],lw=1.35)
            ax.grid(alpha=.2,lw=.7)
            ax.axhline(0,c="#526067",lw=.65,alpha=.7)
            ax.set_xlim(WINDOW)
            if row==2:
                ax.set_xlabel("Время, с")
        rows[0,col].set_title(title,fontweight="bold",fontsize=11)
    for i, label in enumerate(("Ток q, А","Момент, Н·м","Ошибка момента, Н·м")):
        rows[i,0].set_ylabel(label)
    fig.suptitle("Влияние профиля задания q при одинаковом снижении скорости",fontsize=15,
                 fontweight="bold",y=.971)
    fig.text(.5,.899,"Синий — обратная связь, оранжевый штрих — конечное задание, серый пунктир — внешний запрос тока.",
             ha="center",fontsize=10)
    fig.text(.5,.038,"Момент измерен датчиком. Его задание рассчитано по ограниченным d/q и параметрам объекта. Полосы — минимум и максимум за 0,25 мс.",
             ha="center",fontsize=9,color="#414e56")
    FIG.parent.mkdir(parents=True,exist_ok=True)
    fig.savefig(FIG,dpi=150,facecolor="white")
    plt.close(fig)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plot-only",action="store_true")
    args=parser.parse_args()
    saved=HERE/"scenario_plot.npz"
    if not args.plot_only:
        result={}
        for case in CASES:
            result.update(compact_case(case))
        np.savez_compressed(saved,**result)
    with np.load(saved) as archive:
        plot(archive)
