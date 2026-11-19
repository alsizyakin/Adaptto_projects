"""Plot the matched speed-ramp controls on the F07 negative-torque profile."""
import argparse
import json
import numpy as np
from analyse import HERE, IMAGES, WORK, read_result, plt, draw_line, fmt

PROFILES=("T3_acc_neg","T3_acc_neg_half","T3_acc_neg_hold")
CASES=("nom","saved")


def extract():
    manifest={c["id"]:c for c in json.loads((WORK/"manifest.json").read_text())}
    arrays={}
    # Preserve every FOC sample for the first 25 ms. Thereafter 50 µs suffices for this comparison.
    for p in PROFILES:
        for fault in CASES:
            key=f"{p}_F07_cc_440_{fault}"
            g=read_result(WORK/"results"/(key+".mat"),manifest[key])
            keep=(g["t"]>=1.49) & ((g["t"]<1.525) | (np.arange(len(g["t"]))%5==0))
            for sig in ("t","w","ed","eq","iphys","bq"):
                arrays[f"{p}_{fault}_{sig}"]=g[sig][keep].astype(np.float64 if sig=="t" else np.float32)
    np.savez_compressed(HERE/"acceleration_controls.npz",**arrays)
    return arrays


def draw(arrays):
    colors=("#1371a7","#b44525")
    titles=("Разгон 5920 рад/с²","Разгон 2960 рад/с²","Удержание 240 рад/с")
    fig,axes=plt.subplots(5,3,figsize=(14.3,9.3),sharex=True,sharey="row",layout="constrained")
    for col,p in enumerate(PROFILES):
        axes[0,col].set_title(titles[col])
        for row,(sig,label) in enumerate((("w","Скорость, рад/с"),("ed","Ток d минус задание, А"),
                                          ("eq","Ток q минус задание, А"),("iphys","Физический модуль тока, А"),
                                          ("bq","Бюджет q, В"))):
            ax=axes[row,col]
            for fault,color,legend,ls in zip(CASES,colors,("Эталон","Сохранённые отклонения"),("--","-")):
                head=f"{p}_{fault}_"; x=arrays[head+"t"]
                draw_line(ax,x,arrays[head+sig],color,legend,ls=ls)
            if row==3:
                ax.axhline(441,ls=":",color="#596067",lw=.9,label="441 А")
            ax.axvline(1.5,color="#485057",lw=.7,ls=":")
            ax.grid(alpha=.2)
            if col==0: ax.set_ylabel(label)
            if row in (0,3) and col==0: ax.legend(fontsize=7,loc="best")
            if row in (1,2):
                peaks=[float(np.max(abs(arrays[f"{p}_{f}_{sig}"]))) for f in CASES]
                ax.text(.98,.05,f"макс. |ошибка| {fmt(peaks[0])} / {fmt(peaks[1])} А",
                        transform=ax.transAxes,ha="right",fontsize=8,bbox={"facecolor":"white","alpha":.76,"edgecolor":"none"})
        axes[-1,col].set_xlabel("Время, с")
    fig.suptitle("F07 · C/C · внешний запрос −210 А · общая предыстория до 1,5 с")
    fig.savefig(IMAGES/"acceleration_controls.png",dpi=140)
    plt.close(fig)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plot-only",action="store_true")
    args=parser.parse_args()
    if args.plot_only:
        with np.load(HERE/"acceleration_controls.npz") as z:
            draw(z)
    else:
        draw(extract())
