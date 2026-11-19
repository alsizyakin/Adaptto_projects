"""Compare F07 integral-gain and FF runs with the unchanged controller on each machine."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.io import loadmat

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
WORK = ROOT / "tmp/f07_gain_ff_trial"
ARCHIVE = ROOT / "tmp/qs_validation_20261119/results"
PLOTS = ROOT / "docs/img/control_fixes/f07_gain_ff_trial"
archive_spec = importlib.util.spec_from_file_location(
    "validation_analysis", HERE.parent / "qs_validation_20261119/analyse.py")
archive_helpers = importlib.util.module_from_spec(archive_spec)
archive_spec.loader.exec_module(archive_helpers)
spans, draw_line = archive_helpers.spans, archive_helpers.draw_line

CODE = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
FIELDS = ("t w wcmd qext id iq idref iqref iphys bq ud uq torque cmd trim enorm "
          "trimUsed ffRaw ffApplied kApplied ffScale fwError dtFOC peakI nPeakTime "
          "nativeOver441Total nativeOver441Longest caseJSON").split()
LD_CONTROLLER = .000310
BAND = 8.4
BLUE, RED, GRAY, GREEN = "#2471a1", "#bb4c2c", "#565e66", "#277c60"


def load_run(path):
    d=loadmat(path,simplify_cells=True,variable_names=FIELDS)
    cfg=json.loads(d.pop("caseJSON"))
    t=d["t"]
    if np.any(np.diff(t)<=0) or abs(t[-1]-cfg["stop"])>1.2e-5:
        raise ValueError(f"Incomplete time series in {path}")
    for name in "w wcmd qext id iq idref iqref iphys bq ud uq torque cmd trim enorm".split():
        if np.shape(d[name])!=t.shape or not np.isfinite(d[name]).all():
            raise ValueError(f"Invalid {name} in {path}")
    d["ed"] = d["id"]-d["idref"]
    d["eq"] = d["iq"]-d["iqref"]
    psi,ld,lq,_=np.array([.1024,LD_CONTROLLER,.000305,.020])*(1+np.array(cfg["errors"]))
    d["mref"]=16.5*(psi+(ld-lq)*d["idref"])*d["iqref"]
    d["em"]=d["torque"]-d["mref"]
    return d,cfg


def intervals(c):
    """Jointly constant input intervals, generated from the actual input knots."""
    knots=np.unique(np.r_[0.,c["speed_t"],c["q_t"],c["stop"]])
    w=np.interp(knots,c["speed_t"],c["speed_v"])
    q=np.interp(knots,c["q_t"],c["q_v"])
    pos=np.flatnonzero((np.abs(np.diff(w))<1e-9)&(np.abs(np.diff(q))<1e-9))
    if not len(pos):
        return []
    groups=np.split(pos,np.flatnonzero(np.diff(pos)>1)+1)
    return [(knots[g[0]],knots[g[-1]+1],w[g[0]],q[g[0]]) for g in groups
            if knots[g[-1]+1]-knots[g[0]] >= .075-1e-8]


def first_event(t,cond):
    ix=np.flatnonzero(cond)
    return float(t[ix[0]]) if len(ix) else None


def transitions(y,threshold):
    # Count only excursions reaching the other edge of the deadband.
    states=np.sign(y[np.abs(y)>=threshold])
    return int(np.count_nonzero(np.diff(states)))


def ripple(y,threshold):
    mean=float(np.mean(y,dtype=np.float64))
    dy=y.astype(float)-mean
    return dict(mean=mean,peak_to_peak=float(np.ptp(y)),ac_rms=float(np.sqrt(np.mean(dy**2))),
                transitions=transitions(dy,threshold))


def stats(g,a,b):
    t=g["t"]
    i0=np.searchsorted(t,a-1e-10)
    i1=np.searchsorted(t,b+1e-10,side="right")
    t=t[i0:i1]
    out={}
    for field in ("ed","eq"):
        y=g[field][i0:i1]
        runs=spans(t, np.abs(y)>100)
        out[field+"_peak_A"]=float(np.max(np.abs(y)))
        out[field+"_rms_A"]=float(np.sqrt(np.mean(y.astype(float)**2)))
        out[field+"_gt100_longest_ms"]=float(runs[:,2].max(initial=0)*1e3)
        out[field+"_gt100_total_ms"]=float(runs[:,2].sum()*1e3)
    iv=g["iphys"][i0:i1]
    idx=int(np.argmax(iv))
    out.update(i_peak_foc_A=float(iv[idx]),i_peak_t_s=float(t[idx]),
               bq_below_0p1_first_s=first_event(t,g["bq"][i0:i1]<.1),
               err_gt8p4_first_s=first_event(t,np.maximum(abs(g["ed"][i0:i1]),abs(g["eq"][i0:i1]))>BAND),
               m_error_peak_Nm=float(np.max(np.abs(g["em"][i0:i1]))))
    return out


def analysis_windows(c):
    end=c["stop"]
    if c["profile"].startswith("T3_acc_"):
        return {"acceleration_and_hold":(1.5,end),"common_history":(.05,1.5)}
    if c["profile"].startswith("T3_w"):
        ff=next(t0 for t0,t1,x0,x1 in zip(c["q_t"],c["q_t"][1:],c["q_v"],c["q_v"][1:]) if x0!=x1)
        return {"zero_q_entry":(.1,ff),"q_transitions_on_plateau":(ff,end)}
    if c["profile"].startswith("T2_"):
        return {"deceleration_and_hold":(2.,end),"common_history":(.05,2.)}
    return {"after_start":(.05,end)}


def check_pair(g,h):
    if not np.array_equal(g["t"],h["t"]):
        raise ValueError("Time grid mismatch")
    delta={name:float(np.max(np.abs(g[name]-h[name]))) for name in ("qext","wcmd","w")}
    if delta["wcmd"]>.02 or delta["qext"]>.02 or delta["w"]>.1:
        raise ValueError(f"Unmatched trajectories {delta}")
    return delta


def summarise(g,c):
    t=g["t"]
    holds=[]
    for a,b,w,q in intervals(c):
        ok=(t>=a-1e-10)&(t<=b+1e-10)
        inside=np.maximum(np.abs(g["ed"][ok]),np.abs(g["eq"][ok]))<=BAND
        stable=spans(t[ok],inside)
        sustained=stable[stable[:,2]>=.010-1e-9]
        # Constant inputs for at least 50 ms before measurement; use a 50 ms tail when available.
        tail=(t>=max(a+.05,b-.05)-1e-10)&(t<b-1e-10)
        r={k:ripple(g[k][tail],band) for k,band in
           (("idref",1.),("id",1.),("iq",1.),("ed",1.),("eq",1.),("uq",1.),("torque",2.))}
        if r["idref"]["transitions"]>=4:
            signal=g["idref"][tail]-r["idref"]["mean"]
            spectrum=np.abs(np.fft.rfft(signal*np.hanning(len(signal))))
            bins=np.fft.rfftfreq(len(signal),np.median(np.diff(t[tail])))
            r["idref"]["dominant_hz"]=float(bins[1+np.argmax(spectrum[1:])])
        direction=np.sign(q)
        mt=g["torque"][tail]
        metrics={name:float(np.mean(g[name][tail],dtype=np.float64))
                 for name in ("idref","iqref","id","iq","torque","mref","ed","eq")}
        hold=dict(start_s=a,end_s=b,w_rad_s=w,qext_A=q,tail_samples=int(tail.sum()),ripple=r,
                  mean=metrics,
                  torque_opposite_fraction=(float(np.mean(direction*mt < -2)) if direction else None),
                  uq_zero_transitions=transitions(g["uq"][tail],1.),
                  recovery_ms=None if not len(sustained) else max(0.,float((sustained[0,0]-a)*1e3)),
                  settled_at_end=bool(np.max(np.abs(g["ed"][tail]))<=BAND and np.max(np.abs(g["eq"][tail]))<=BAND))
        holds.append(hold)
    out=dict(peak_I_A=float(g["peakI"]),peak_time_s=float(g["nPeakTime"]),
             I_gt441_ms=float(g["nativeOver441Total"]*1000),I_gt441_longest_ms=float(g["nativeOver441Longest"]*1000),
             windows={name:stats(g,a,b) for name,(a,b) in analysis_windows(c).items()},
             after_50ms=stats(g,.05,c["stop"]),holds=holds)
    final=t>=t[-1]-.05
    for field in ("idref","id","iqref","iq","torque","mref","ed","eq","bq","cmd","trim","ffApplied","trimUsed"):
        if field in g and np.shape(g[field])==t.shape:
            out["end_"+field]=float(np.mean(g[field][final],dtype=np.float64))
    if "ffApplied" in g:
        out["peak_FF_Wb"]=float(np.max(np.abs(g["ffApplied"])))
        out["first_FF_1mWb_s"]=first_event(t,np.abs(g["ffApplied"])>.001)
    return out


def cached_summary(path,c):
    cache=WORK/"analysis_cache"/(path.stem+".json")
    sig=[CODE,path.stat().st_size,path.stat().st_mtime_ns]
    if cache.is_file():
        saved=json.loads(cache.read_text())
        if saved["sig"]==sig:
            return saved["summary"]
    g,record=load_run(path)
    for k in ("id","errors","estimates","speed_t","speed_v","q_t","q_v","vdc","Kpsi","ffGain"):
        if k in record and record[k]!=c[k]:
            raise ValueError(f"{path.name}: mismatch on {k}")
    out=summarise(g,c)
    if "baseId" in c:
        old,_=load_run(ARCHIVE/(c["baseId"]+".mat"))
        out["vs_stock_inputs"]=check_pair(g,old)
        out["vs_stock_peak_delta_A"]=out["peak_I_A"]-float(old["peakI"])
        out["vs_stock_signal_delta"]={name:float(np.max(np.abs(g[name]-old[name])))
                                        for name in ("idref","iqref","id","iq","bq","ud","uq","iphys","torque")}
    cache.parent.mkdir(exist_ok=True,parents=True)
    cache.write_text(json.dumps(dict(sig=sig,summary=out),allow_nan=False))
    return out


def detail_range(c,g,b):
    p=c["profile"];t=g["t"]
    if p.startswith("T3_acc_"): return 1.495,min(1.545,t[-1])
    if p.startswith("T2_"): return 1.98,min(2.13,t[-1])
    for case in (g,b):
        if case["peakI"]>441:
            peak=float(case["nPeakTime"])
            # Include onset on the leading side of the actual largest peak.
            return max(0.,peak-.025),min(t[-1],peak+.025)
        event=first_event(t,(t>.05)&((abs(case["ed"])>100)|(abs(case["eq"])>100)))
        if event is not None:
            depleted=spans(t,(t>.05)&(case["bq"]<.1))
            if len(depleted):
                start,stop,length=depleted[np.argmax(depleted[:,2])]
                if length>.05 and start<=event<=stop:
                    event=start
            return max(0.,event-.012),min(t[-1],event+.034)
    pick=t[np.argmax((t>.05)*(np.abs(g["ed"])+np.abs(g["eq"])))]
    return max(0.,pick-.012),min(t[-1],pick+.034)


def plot_case(c,d,gbase,gnom):
    fig,axes=plt.subplots(6,2,figsize=(13,12),sharex="col",layout="constrained")
    t=d["t"];a,b=detail_range(c,d,gbase)
    title=f"{c['profile']}  ·  {c['fault']}  ·  {c['mode'].upper()}  ·  Kψ = {c['Kpsi']:g}, FF = {c['ffGain']:g}"
    fig.suptitle(title,fontsize=14)
    axes[0,0].set_title("Весь профиль")
    axes[0,1].set_title("Участок перехода")
    for j,mask in enumerate((np.ones(len(t),dtype=bool),(t>=a)&(t<=b))):
        for row,(key,label,cmd) in enumerate((("id","d, А","idref"),("iq","q, А","iqref"),
                                               ("torque","Момент, Н·м","mref"),("iphys","Модуль тока, А",""),
                                               ("bq","Бюджет q, В",""),("cmd","Команда ОП, А",""))):
            ax=axes[row,j]
            scale=1/LD_CONTROLLER if key=="cmd" else 1.
            def line(g,signal,col,lab,ls="-",lw=1.4):
                draw_line(ax,t[mask],g[signal][mask]*scale,col,lab,ls=ls,lw=lw)
            line(gbase,key,GRAY,"Штатные K/FF, та же машина","--")
            if gnom is not None:
                line(gnom,key,GREEN,"Номинал, те же K/FF",":")
            line(d,key,BLUE,"Проверяемая настройка")
            if cmd:
                line(d,cmd,RED,"Конечное задание",":")
            if key=="cmd" and "ffApplied" in d:line(d,"ffApplied",RED,"Вклад FF",":")
            if key=="iphys":
                ax.axhline(420,color="#b4a582",ls=":",lw=.9)
                ax.axhline(441,color="#8b7749",ls="--",lw=.9)
            if j==0:
                ax.set_ylabel(label)
                if row in (0,5):ax.legend(fontsize=7,loc="best",ncols=2)
            ax.grid(alpha=.23)
        axes[-1,j].set_xlabel("Время, с")
    PLOTS.mkdir(parents=True,exist_ok=True)
    fig.savefig(PLOTS/(c["id"]+".png"),dpi=114)
    plt.close(fig)


def num(val,n=1):
    return f"{val:.{n}f}".replace(".",",")


def plot_screen(rows,results,baselines):
    """Keep the two input factors visible and use a common scale for each physical quantity."""
    groups = [
        ("T3_acc_neg_F07_cc_440_nom", "Разгон с генераторным током\nНоминальная машина"),
        ("T3_w450_F07_cc_440_nom", "Разгон и смена q при 450 рад/с\nНоминальная машина"),
        ("T3_w450_F07_cc_440_ich_high", "Разгон и смена q при 450 рад/с\nПовышенный характеристический ток"),
    ]
    colors = [BLUE, GREEN, RED]
    fig, axs = plt.subplots(1,2,figsize=(12.8,5.8),sharey=True,layout="constrained")
    settings = sorted({(int(r["Kpsi"]),r["ffGain"]) for r in rows if r["baseId"] in dict(groups)})
    ypos = np.arange(len(settings))
    for j,(group,title) in enumerate(groups):
        by_setting = {(10000,0.):baselines[group]}
        by_setting.update({(r["Kpsi"],r["ffGain"]):results[r["id"]]
                           for r in rows if r["baseId"]==group})
        y = ypos+(j-1)*.20
        for col, ax in enumerate(axs):
            def ordinate(s):
                if col == 0:
                    return s["peak_I_A"]
                return max(s["after_50ms"][s0+"_gt100_longest_ms"] for s0 in ("ed","eq"))
            x=[ordinate(by_setting[s]) if s in by_setting else np.nan for s in settings]
            ax.scatter(x,y,s=35,marker=["o","s","^"][j],c=colors[j],label=title)
    axs[0].set_yticks(ypos,[f"{k:>5}   /   {num(f,1)}" for k,f in settings])
    axs[0].set_ylabel("Kψ   /   вес FF")
    axs[0].invert_yaxis()
    axs[0].axvline(420,color="#a89770",lw=1,ls=":")
    axs[0].axvline(441,color="#8a7346",lw=1,ls="--")
    axs[0].set_title("Максимальный ток на сетке датчиков, А")
    axs[1].set_title("Самая долгая ошибка по d или q выше 100 А, мс")
    for ax in axs:
        ax.grid(axis="both",alpha=.20)
        ax.set_axisbelow(True)
    handles,labels=axs[1].get_legend_handles_labels()
    fig.legend(handles,labels,loc="outside lower center",ncols=3,fontsize=9,frameon=False)
    fig.suptitle("Испытание F07 при 440 В с выключенными оценщиками",fontsize=15)
    fig.savefig(PLOTS/"factor_screen.png",dpi=130)
    plt.close(fig)


def plot_plateau(rows):
    group="T2_fast_F07_cc_440_nom"
    wanted=[r for r in rows if r["baseId"]==group]
    if not wanted:
        return
    cases=[(ARCHIVE/(group+".mat"),"10 000 / 0",GRAY)]
    cases.extend((WORK/"results"/(r["id"]+".mat"),
                  f"{r['Kpsi']:g} / {num(r['ffGain'])}",RED if r["ffGain"] else BLUE)
                 for r in wanted)
    fig,axes=plt.subplots(4,1,figsize=(10.5,7.1),sharex=True,layout="constrained")
    for path,lab,col in cases:
        g,_=load_run(path)
        t=g["t"]
        keep=(t>=1.488-1e-10)&(t<1.5)
        for ax,(key,ytitle) in zip(axes,[("idref","Задание d, А"),("iqref","Задание q, А"),
                                         ("torque","Момент, Н·м"),("uq","Команда uq, В")]):
            ax.plot(t[keep],g[key][keep],color=col,lw=1.15,label=lab)
            ax.set_ylabel(ytitle)
            ax.grid(alpha=.14)
    axes[0].legend(title="Kψ / вес FF",loc="upper center",bbox_to_anchor=(.5,1.38),ncol=len(cases),
                   frameon=False,fontsize=9)
    axes[-1].set_xlabel("Время, с")
    fig.suptitle("Колебания на полке 240 рад/с при внешнем задании q = +300 А\n"
                 "T2_fast, C/C, номинальная машина, 440 В",fontsize=14)
    fig.savefig(PLOTS/"T2_plateau_240.png",dpi=130)
    plt.close(fig)


def save_table(rows,results,baselines):
    lines=["# Ток, слежение и установившиеся колебания F07","",
           "Для каждой машины приведён штатный прогон Kψ = 10000 с выключенной FF на том же профиле. Осциллограммы также содержат результат номинальной машины с проверяемой настройкой, если в опыте была ошибка параметров. Пик модуля тока и длительность превышения 441 А взяты по исходной сетке датчиков. Длительности ошибок определены на тактах FOC после первых 50 мс. На графиках модуля тока тонкая точечная линия соответствует 420 А, штриховая — 441 А.","",
           "Полкой считается период не короче 75 мс с постоянными внешними заданиями скорости и тока q. Отдельно проверено восстановление за десять непрерывных миллисекунд в полосе ±8,4 А по обеим осям. Размах и действующее значение переменной составляющей рассчитаны по последним 50 мс полки с пропуском первых 50 мс для коротких выдержек. Колонки таблицы содержат наибольшие размахи и число полок, на которых в этом окне хотя бы один отсчёт покинул полосу. В JSON приведены интервалы измерения и результаты по каждой полке. Переход через среднее засчитывается при достижении противоположного края зоны ±1 А, ±1 В или ±2 Н·м. Для uq также подсчитаны переходы через нуль с зоной ±1 В.","",
           "![Сравнение усиления и FF](../../../img/control_fixes/f07_gain_ff_trial/factor_screen.png)",""]
    for key in dict.fromkeys(r["baseId"] for r in rows):
        entries=[r for r in rows if r["baseId"]==key]
        b=baselines[key]
        lines.extend(["## "+key,"",
                      "| Kψ / FF | Пик тока, А | Время >441 А, мс | Самая долгая ошибка d/q >100 А, мс | Макс. размах задания d / момента на полках, А / Н·м | Полок вне ±8,4 А в конце |",
                      "|---|---:|---:|---:|---:|---:|"])
        for name,stat in [("10000 / 0 (архив)",b)]+[(f"[{r['Kpsi']:g} / {r['ffGain']:g}](../../../img/control_fixes/f07_gain_ff_trial/{r['id']}.png)",results[r["id"]]) for r in entries]:
            holds=stat["holds"]
            duration=[stat["after_50ms"][f"e{a}_gt100_longest_ms"] for a in ("d","q")]
            swings=[max((h["ripple"][k]["peak_to_peak"] for h in holds),default=0.) for k in ("idref","torque")]
            lines.append(f"| {name} | {num(stat['peak_I_A'])} | {num(stat['I_gt441_ms'],2)} | {num(duration[0],2)} / {num(duration[1],2)} | {num(swings[0],2)} / {num(swings[1],2)} | {sum(not h['settled_at_end'] for h in holds)} из {len(holds)} |")
        lines.append("")
        if key=="T2_fast_F07_cc_440_nom":
            lines.extend(["Размах колебаний на полке 240 рад/с измерен за 1,45–1,50 с. Рисунок показывает последние 12 мс этой выдержки.","",
                          "| Kψ / FF | Размах / RMS переменной части d*, А | Размах / RMS переменной части момента, Н·м | Частота d*, Гц | Переходы uq через ноль |",
                          "|---|---:|---:|---:|---:|"])
            for label,s in [("10000 / 0 (архив)",b)]+[(f"{r['Kpsi']:g} / {r['ffGain']:g}",results[r["id"]]) for r in entries]:
                h=next(h for h in s["holds"] if abs(h["w_rad_s"]-240)<1)
                d,m=h["ripple"]["idref"],h["ripple"]["torque"]
                hz=num(d["dominant_hz"],0) if "dominant_hz" in d else "—"
                lines.append(f"| {label} | {num(d['peak_to_peak'],2)} / {num(d['ac_rms'],2)} | {num(m['peak_to_peak'],2)} / {num(m['ac_rms'],2)} | {hz} | {h['uq_zero_transitions']} |")
            lines.extend(["","Частота — максимум спектра задания d за 50 мс с окном Ханна, разрешение 20 Гц.","",
                          "![Полка 240 рад/с при внешнем q +300 А](../../../img/control_fixes/f07_gain_ff_trial/T2_plateau_240.png)",""])
        if not key.startswith("T3_w450"):
            continue
        lines.extend(["Полки с ненулевым заданием q при 450 рад/с. Для каждой настройки показана полка с наибольшим модулем средней ошибки отработки конечного задания q. Последняя колонка учитывает все проверенные полки. Противоположный момент фиксируется при выходе за 2 Н·м в сторону, обратную знаку внешнего задания q.","",
                      "| Kψ / FF | Полка, с | Внешнее q, А | Конечное q*, А | Фактическое q, А | Расчётный / фактический момент, Н·м | Полок с противоположным моментом |",
                      "|---|---:|---:|---:|---:|---:|---:|"])
        trials=[("10000 / 0 (архив)",b)]
        trials += [(f"{r['Kpsi']:g} / {r['ffGain']:g}",results[r["id"]]) for r in entries]
        for name,stat in trials:
            holds=[h for h in stat["holds"] if abs(h["w_rad_s"]-450)<.1 and abs(h["qext_A"])>1]
            worst=max(holds,key=lambda h:abs(h["mean"]["eq"]))
            m=worst["mean"]
            wrong=sum(h["torque_opposite_fraction"]>0 for h in holds)
            lines.append(f"| {name} | {num(worst['start_s'],3)}–{num(worst['end_s'],3)} | {num(worst['qext_A'])} | {num(m['iqref'])} | {num(m['iq'])} | {num(m['mref'])} / {num(m['torque'])} | {wrong} из {len(holds)} |")
        lines.append("")
    (HERE/"results.md").write_text("\n".join(lines)+"\n")


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--partial",action="store_true")
    ap.add_argument("--metrics-only",action="store_true")
    args=ap.parse_args()
    rows=json.loads((HERE/"manifest.json").read_text())
    old={r["id"]:r for r in json.loads((HERE.parent/"qs_validation_20261119"/"manifest.json").read_text())}
    missing=[r["id"] for r in rows if not (WORK/"results"/(r["id"]+".mat")).exists()]
    if missing and not args.partial:raise RuntimeError(f"{len(missing)} unfinished cases")
    done=[r for r in rows if r["id"] not in missing]
    bases={b:cached_summary(ARCHIVE/(b+".mat"),old[b]) for b in dict.fromkeys(r["baseId"] for r in rows)}
    metrics={r["id"]:cached_summary(WORK/"results"/(r["id"]+".mat"),r) for r in done}
    (HERE/"metrics.json").write_text(json.dumps({"stock":bases,"trials":metrics},indent=1,allow_nan=False)+"\n")
    if not args.metrics_only:
        for r in done:
            rp=WORK/"results"/(r["reference"]+".mat")
            if not rp.exists(): continue
            path=WORK/"results"/(r["id"]+".mat")
            base=ARCHIVE/(r["baseId"]+".mat")
            image=PLOTS/(r["id"]+".png")
            if image.is_file() and image.stat().st_mtime_ns>max(
                p.stat().st_mtime_ns for p in (Path(__file__),rp,path,base)):
                continue
            d,_=load_run(path)
            b,_=load_run(base)
            n=None
            if r["id"]!=r["reference"]:
                n,_=load_run(rp)
                check_pair(d,n)
            plot_case(r,d,b,n)
        if not missing:
            plot_screen(done,metrics,bases)
            plot_plateau(done)
            save_table(done,metrics,bases)
    print(f"{len(done)}/{len(rows)} completed, {len(bases)} stock controls")


if __name__=="__main__":
    main()
