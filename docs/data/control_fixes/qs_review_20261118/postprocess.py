"""Run from the project root after run_saved_review.m. Use --plot-only with archived bins."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.io import loadmat

WORK = Path("tmp/qs_review_20261118")
ARCHIVE = Path("docs/data/control_fixes/qs_review_20261118")
FIGURES = Path("docs/img/control_fixes/qs_review_20261118")
CASES = ("F06", "F06_CC", "F07", "F07_CC")
BIN = 0.0005


def episodes(t, condition):
    """Right-open time intervals, holding each sample until the next timestamp."""
    transitions = np.flatnonzero(np.diff(np.r_[False, condition[:-1], False]))
    starts, ends = transitions[::2], transitions[1::2]
    if not starts.size:
        return dict(total_s=0, longest_s=0, longest_interval_s=None, count=0)
    widths = t[ends] - t[starts]
    j = np.argmax(widths)
    return dict(total_s=float(widths.sum()), longest_s=float(widths[j]),
                longest_interval_s=[float(t[starts[j]]), float(t[ends[j]])], count=len(starts))


def compact(t, y, edges):
    starts = np.searchsorted(t, edges[:-1])
    assert (np.diff(starts) > 0).all()
    # Last bin includes the final sample.
    count = np.diff(np.r_[starts, len(t)])
    return np.stack((np.add.reduceat(y, starts)/count,
                     np.minimum.reduceat(y, starts), np.maximum.reduceat(y, starts))).astype("float32")


def analyse(case):
    directory = WORK / case
    cfg = json.loads((directory / "config.json").read_text())
    m = loadmat(directory / "raw_work.mat", simplify_cells=True)["data"]
    t = m["ref"]["t"]
    tabc = m["abc"]["t"]
    phase = m["abc"]["y"]
    physical = np.sqrt((2/3) * np.square(phase).sum(axis=1))
    assert all(np.isfinite(v["y"]).all() for v in m.values())
    assert np.array_equal(tabc, m["speed"]["t"])
    assert all(np.array_equal(t, m[n]["t"]) for n in ("id", "iq", "ud", "uq", "cmd", "enorm"))
    assert t[-1] == tabc[-1] == float(cfg["stop"])
    dref, qref = m["ref"]["y"].T
    d, q, ud, uq, cmd = [m[n]["y"] for n in ("id", "iq", "ud", "uq", "cmd")]
    ed, eq = d-dref, q-qref
    peakindex = np.argmax(physical)
    peak_time = tabc[peakindex]
    k = np.searchsorted(t, peak_time, side="right")-1
    ulimit = cfg["VDC"] * cfg["mMaxCurrent"]/np.sqrt(3)
    threshold = cfg["Is_max"]
    peak = dict(I_A=physical[peakindex], t_s=peak_time, omega_m_rad_s=m["speed"]["y"][peakindex],
                controller_sample_s=t[k], id=d[k], iq=q[k], idref=dref[k], iqref=qref[k],
                ud=ud[k], uq=uq[k], cmd_Wb=cmd[k])
    windows = {}
    for name, a, b in (("hold240_negative_q",1.25,1.48),("hold832",1.65,2.0),
                       ("hold832_settled_external_q",1.75,1.98),("hold50_final",3.95,4.0)):
        ix = (t>=a)&(t<b)
        windows[name] = dict(start_s=a, end_s=b, d_rms_error_A=float(np.sqrt(np.mean(ed[ix]**2))),
                             q_rms_error_A=float(np.sqrt(np.mean(eq[ix]**2))),
                             d_max_error_A=float(np.max(abs(ed[ix]))), q_max_error_A=float(np.max(abs(eq[ix]))))
    virtual_d = cmd/cfg["Ld"]
    metrics = dict(config=cfg, finite=True, final_time_s=t[-1], peak=peak,
        max_reference_A=np.max(np.hypot(dref,qref)), max_phase_sum_A=np.abs(phase.sum(axis=1)).max(),
        current_above_420=episodes(tabc,physical>threshold),current_above_441=episodes(tabc,physical>1.05*threshold),
        sustained_error_d_gt100_after_50ms=episodes(t,(t>=0.05)&(abs(ed)>100)),
        sustained_error_q_gt100_after_50ms=episodes(t,(t>=0.05)&(abs(eq)>100)),
        cmd_over_Ld_min_A=virtual_d.min(), cmd_over_Ld_below_minus420=episodes(t,virtual_d < -threshold-1e-8),
        idref_at_minus420=episodes(t,dref<=-threshold+0.01),
        positive_d_corner=episodes(t,(abs(ud-ulimit)<0.01)&(abs(uq)<0.10)),
        negative_d_corner=episodes(t,(abs(ud+ulimit)<0.01)&(abs(uq)<0.10)), windows=windows)
    edges=np.linspace(0,t[-1],round(t[-1]/BIN)+1)
    signals={"t":(edges[:-1]+edges[1:])/2}
    for name, y, times in (("physical",physical,tabc),("refmag",np.hypot(dref,qref),t),
                            ("id",d,t),("iq",q,t),("idref",dref,t),("iqref",qref,t),
                            ("ud",ud,t),("uq",uq,t),("cmd_over_ld",virtual_d,t),("speed",m["speed"]["y"],tabc)):
        signals[name] = compact(times,y,edges)
    np.savez_compressed(ARCHIVE/(case+".npz"),**signals)
    return metrics


def draw():
    fig,axes=plt.subplots(4,2,sharex=True,sharey="row",figsize=(14,10.5),layout="constrained")
    for column,version in enumerate(("F06","F07")):
        ax=axes[:,column]
        for label,suffix,color in (("E/E","","#2563a4"),("C/C","_CC","#cd6221")):
            with np.load(ARCHIVE/(version+suffix+".npz")) as x:
                t=x["t"]
                for row,actual,ref in ((0,"physical",None),(1,"iq","iqref"),(2,"id","idref"),(3,"uq",None)):
                    mean,lo,hi=x[actual]
                    ax[row].fill_between(t,lo,hi,color=color,alpha=.15,linewidth=0)
                    ax[row].plot(t,mean,color=color,lw=1.1,label=label)
                    if ref:
                        ax[row].plot(t,x[ref][0],color=color,lw=.95,ls="--")
        ax[0].set_title(version)
        ax[0].axhline(420,color=".28",ls=":",lw=1.1,label="420 А")
        ax[0].legend(fontsize=8,ncols=3,loc="upper right")
        ax[3].axhline(0,color=".4",lw=.8)
        for row,title in enumerate(("Физический |I|, А","Iq и задание, А","Id и задание, А","Uq, В")):
            if column==0:
                ax[row].set_ylabel(title)
            ax[row].grid(alpha=.2)
            ax[row].axvspan(1.6,2.0,alpha=.05,color="k")
        ax[-1].set_xlabel("Время, с")
    fig.suptitle("F06 и F07 на сохранённом профиле скорости и переменного Iq\n"
                 "E/E — обе оценки, C/C — номиналы. Сплошные — фактические сигналы, штриховые — задания\n"
                 "Линии — средние выборок за 0,5 мс, полосы — минимум и максимум. Затенена полка 832 рад/с.",fontsize=12)
    FIGURES.mkdir(parents=True,exist_ok=True)
    fig.savefig(FIGURES/"comparison.png",dpi=135)
    plt.close(fig)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--plot-only",action="store_true")
    args=p.parse_args()
    if not args.plot_only:
        results={case:analyse(case) for case in CASES}
        result=dict(method="Is=sqrt(2/3*sum(iabc^2)); peak on native abc grid, control values held on FOC grid. Durations use right-open native sample intervals. RMS/controller errors relative to final references on uniform FOC grid. Near Idref limit means within .01 A; d-corner means abs(Ud ± Umax)<.01 V and abs(Uq)<.10 V, not a PI state.",cases=results)
        (ARCHIVE/"dynamic_summary.json").write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n")
    draw()
