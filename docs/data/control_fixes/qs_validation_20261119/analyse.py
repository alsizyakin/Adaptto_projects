"""Compare field-weakening test runs with the nominal plant of the same model."""
import argparse
import hashlib
import json
import os
from collections import Counter
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy import ndimage
from scipy.io import loadmat

REVISION = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
WORK = ROOT / "tmp/qs_validation_20261119"
IMAGES = ROOT / "docs/img/control_fixes/qs_validation_20261119"
CURRENT_LIMIT = 420.
FOLLOW_BAND = 8.4
START = .05
NOMINAL = np.array([.1024, .000310, .000305, .02])  # psi, Ld, Lq, Rs
POLE_PAIRS = 11
BLUE, ORANGE, GRAY = "#12639a", "#bc521e", "#58616b"
LABELS = {
    "track_d": "ошибка d >100 А дольше 20 мс",
    "track_q": "ошибка q >100 А дольше 20 мс",
    "short_d": "кратковременная ошибка d >100 А (до 20 мс)",
    "short_q": "кратковременная ошибка q >100 А (до 20 мс)",
    "plateau": "ошибка >8,4 А на установившейся достижимой полке",
    "over_repeat": "повторные превышения 441 А",
    "over_single": "одиночное превышение 441 А",
    "voltage_start": "команда напряжения выше предела более чем на 1 В при пуске",
    "voltage_run": "команда напряжения выше предела более чем на 1 В после пуска",
}


def read_result(path, c):
    raw = loadmat(path, simplify_cells=True)
    keys = "t w qext id iq idref iqref torque ud uq bq trim iphys".split()
    g = {k: np.atleast_1d(raw[k]).astype(float) for k in keys}
    t = g["t"]
    if any(v.shape != t.shape or not np.isfinite(v).all() for v in g.values()):
        raise ValueError(f"{c['id']}: inconsistent or non-finite samples")
    if abs(t[0]) > 1e-8 or abs(t[-1]-c["stop"]) > 1.2e-5 or np.any(np.diff(t) <= 0):
        raise ValueError(f"{c['id']}: incomplete or irregular time base")
    for k in ("uqreq","enorm","cmd","psi","lq","ufw"):
        if k in raw and np.shape(raw[k]) == t.shape:
            g[k] = np.asarray(raw[k], dtype=float)
    for k in ("peakI","nPeakTime","nativeOver420Total","nativeOver420Longest","nativeOver441Total","nativeOver441Longest","speedProfileError","qProfileError"):
        if k in raw and np.size(raw[k]) == 1:
            g[k] = float(raw[k])
    cfg=json.loads(raw["configJSON"]) if "configJSON" in raw else {}
    if cfg:
        if (not np.allclose([cfg[p] for p in ("Psi","Ld","Lq","Rs")],NOMINAL,rtol=1e-10,atol=1e-12)
                or cfg["PolePairs"]!=POLE_PAIRS or cfg["Is_max"]!=CURRENT_LIMIT):
            raise ValueError(f"{c['id']}: changed nominal parameters")
        actual=json.loads(raw["caseJSON"])
        if (actual["id"] != c["id"] or actual["errors"] != c["errors"]
                or actual["estimates"] != c["estimates"] or actual["vdc"] != c["vdc"]):
            raise ValueError(f"{c['id']}: result parameters do not match manifest")
    psi, ld, lq, rs = NOMINAL*(1+np.asarray(c["errors"]))
    g["ed"] = g["id"]-g["idref"]
    g["eq"] = g["iq"]-g["iqref"]
    g["mref"] = 1.5*POLE_PAIRS*(psi+(ld-lq)*g["idref"])*g["iqref"]
    g["em"] = g["torque"]-g["mref"]
    g["idq_ref"] = np.hypot(g["idref"],g["iqref"])
    g["cap"] = np.abs(g["qext"])-np.abs(g["iqref"])
    omega = POLE_PAIRS*g["w"]
    g["ud_stat"] = rs*g["idref"]-omega*lq*g["iqref"]
    g["uq_stat"] = rs*g["iqref"]+omega*(psi+ld*g["idref"])
    g["u_stat"] = np.hypot(g["ud_stat"],g["uq_stat"])
    g["umag"] = np.hypot(g["ud"],g["uq"])
    g["u_pct"] = g["umag"]*100/(c["vdc"]*.98/np.sqrt(3))
    for k in ("u_terminal","uterm","utermmag","terminalU","uphys"):
        if k in raw and np.shape(raw[k]) == t.shape:
            g["term_pct"]=np.asarray(raw[k],dtype=float)*100/(c["vdc"]*.98/np.sqrt(3))
            break
    return g


def spans(t, flag):
    # Piecewise-constant FOC signals. An unclosed last event is censored at t[-1].
    a = np.flatnonzero(np.diff(np.r_[False,flag,False]))
    if not a.size:
        return np.empty((0,3))
    begin = t[a[::2]]
    end = t[np.minimum(a[1::2],len(t)-1)]
    out = np.column_stack((begin,end,end-begin))
    return out[out[:,2] > 0]


def records(seg):
    if not len(seg):
        return {"first":None,"longest":None,"total_s":0.,"count":0}
    return {"first":seg[0].tolist(),"longest":seg[np.argmax(seg[:,2])].tolist(),
            "total_s":float(np.sum(seg[:,2])),"count":len(seg)}


def grouped(seg, gap):
    groups = []
    for a,b,_ in seg:
        if groups and a-groups[-1][1] < gap:
            groups[-1][1] = b
        else:
            groups.append([a,b])
    return [[a,b,b-a] for a,b in groups]


def peak(y, t, ok):
    loc = np.argmax(np.where(ok,np.abs(y),-np.inf))
    return float(abs(y[loc])), float(t[loc])


def rms(y):
    return float(np.sqrt(np.mean(np.square(y))))


def snap(g,i):
    return {k:float(g[k][i]) for k in
            ("t","w","qext","idref","id","iqref","iq","ed","eq","torque","mref","ud","uq","bq","trim","u_stat","umag","u_pct",
             "uqreq","enorm","cmd") if k in g}


def constant_intervals(t, data, size):
    # Rolling span over the PRECEDING 50 ms, including the current sample.
    high = ndimage.maximum_filter1d(data,size=size,origin=(size-1)//2,mode="nearest")
    low = ndimage.minimum_filter1d(data,size=size,origin=(size-1)//2,mode="nearest")
    return high-low


def stationary_mask(g, c):
    t = g["t"]
    lag = int(round(.05/np.median(np.diff(t))))+1
    stationary = (t >= .05)
    for k,band in (("w",.5),("qext",.5),("idref",1.),("iqref",1.)):
        stationary &= constant_intervals(t,g[k],lag) <= band
    # For a stationary reference only. No dynamic voltage or acceleration assumption during ramps.
    feasible = (g["u_stat"] <= c["vdc"]*.98/np.sqrt(3)) & (g["idq_ref"] <= CURRENT_LIMIT+.1)
    return stationary & feasible


def stage_ranges(c):
    knots = np.unique(np.clip(np.r_[0.,c["speed_t"],c["q_t"],c["stop"]],0,c["stop"]))
    return [(float(x),float(y)) for x,y in zip(knots,knots[1:]) if y-x > 1e-5]


def primary_metrics(g,c):
    t = g["t"]
    after = t >= START
    flags, events, timeline = [], {}, {}
    follow = np.maximum(abs(g["ed"]),abs(g["eq"]))
    umax = c["vdc"]*.98/np.sqrt(3)
    ich = NOMINAL[0]*(1+c["errors"][0])/(NOMINAL[1]*(1+c["errors"][1]))
    err_grid = {}
    for key, signal in (("track_d","ed"),("track_q","eq")):
        all_spans = spans(t,after & (abs(g[signal])>100))
        valid = all_spans[all_spans[:,2]>.020+1e-10]
        events[key] = records(all_spans)
        if len(valid):
            flags.append(key)
            timeline[key] = valid.tolist()
        elif len(all_spans):
            short="short_"+signal[1]
            flags.append(short)
            timeline[short]=grouped(all_spans,.001)
        err_grid[signal] = dict(zip(("peak_A","peak_time_s"),peak(g[signal],t,after)))
        err_grid[signal]["rms_A"] = rms(g[signal][after])
    stable = stationary_mask(g,c)
    remaining = spans(t,stable & (follow > FOLLOW_BAND))
    events["plateau"] = records(remaining)
    if len(remaining):
        flags.append("plateau")
        timeline["plateau"] = remaining.tolist()
    above = spans(t,g["iphys"] > 441)
    raw_peak = g.get("peakI",float(np.max(g["iphys"])))
    raw_time = next((g[k] for k in ("nPeakTime","peakTime","peakIt","peakI_time","peakItime","peakI_t") if k in g),
                    t[np.argmax(g["iphys"])])
    over_groups = grouped(above,.010)
    if raw_peak>441 or len(over_groups):
        what = "over_repeat" if len(above)>=2 else "over_single"
        flags.append(what)
        timeline[what] = over_groups if over_groups else [[raw_time,raw_time,0.]]
    voltage_mask = g["umag"]>umax+1.
    events["voltage_all"] = records(spans(t,voltage_mask))
    for name, valid in (("voltage_start",~after),("voltage_run",after)):
        excursions = spans(t,voltage_mask & valid)
        events[name] = records(excursions)
        if len(excursions):
            flags.append(name)
            timeline[name] = grouped(excursions,.001)
    for k, flag in (("I_over_420",g["iphys"]>420),("I_over_441",g["iphys"]>441),
                    ("bq_below_3",g["bq"]<3),("full_u",np.hypot(g["ud"],g["uq"])>=umax-.1),
                    ("uq_negative",g["uq"]<0),("d_beyond_Ich",g["id"]< -ich),
                    ("dref_at_limit",g["idref"]< -419.9),
                    ("unserved_q",g["cap"]>FOLLOW_BAND),
                    ("opposite_torque",(g["torque"]*g["mref"]<0)&(abs(g["mref"])>5)&(abs(g["torque"])>5)&after)):
        events[k] = records(spans(t,flag))
    if c["model"]=="F07":
        events["F07_target_at_3V"] = records(spans(t,g["ud"]**2 >= (c["vdc"]*.95/np.sqrt(3))**2-9))
    if "cmd" in g:
        events["flux_command_beyond_d_current_limit"] = records(spans(t,g["cmd"]/NOMINAL[1] < -CURRENT_LIMIT-.01))
    order = sorted((v[0][0],k) for k,v in timeline.items())
    first = order[0][0] if order else None
    working_times=[max(float(a),START) for name,intervals in timeline.items() if name!="voltage_start"
                   for a,b,_ in intervals if b>START]
    first_working=min(working_times) if working_times else None
    idx = np.argmax(follow*after)
    stage = []
    target_start = START
    if c["profile"].startswith("T1_"):
        target_start=1.15
    if c["profile"].startswith("T2_"):
        target_start=2.
    if c["profile"].startswith("T3_w"):
        target_start=c["speed_t"][-2]
    target = t>=target_start
    target_metrics = {"begin_s":target_start,"peak_I_A":float(np.max(g["iphys"][target]))}
    for err in ("ed","eq"):
        long=records(spans(t,target & (abs(g[err])>100)))["longest"]
        target_metrics[err+"_longest_gt100_s"]=long[2] if long else 0.
        target_metrics[err+"_rms_A"]=rms(g[err][target])
    isolated=records(spans(t,target & stable & (follow>FOLLOW_BAND)))["longest"]
    target_metrics["steady_error_longest_s"]=isolated[2] if isolated else 0.
    for a,b in stage_ranges(c):
        ok = (t>=a)&(t<b-1e-9)
        if not ok.any():
            continue
        cond = follow<=FOLLOW_BAND
        inband = spans(t,ok&cond)
        sustained = inband[inband[:,2]>=.010-1e-9]
        # Recovery from FIRST excursion on this segment. Report ongoing/transferred events separately.
        outs = spans(t,ok&~cond)
        recovery = None
        if len(outs):
            cand = sustained[sustained[:,0]>=outs[0,0]]
            if len(cand):
                recovery = float(cand[0,0]-outs[0,0])
        stage.append({"from":a,"to":b,"Imax":float(np.max(g["iphys"][ok])),
                      "eqmax":float(np.max(abs(g["eq"][ok]))),"edmax":float(np.max(abs(g["ed"][ok]))),
                      "max_external_minus_terminal_q_A":float(np.max(g["cap"][ok])),
                      "eq_rms":rms(g["eq"][ok]),"ed_rms":rms(g["ed"][ok]),
                      "recover_s_from_first_band_exit":recovery,
                      "exited_band":bool(len(outs))})
    return {"id":c["id"],"profile":c["profile"],"model":c["model"],"errors":c["errors"],
            "estimates":c["estimates"],"vdc":c["vdc"],"flags":flags,"first_evidence_s":first,
            "first_evidence":snap(g,np.searchsorted(t,first)) if first is not None else None,
            "first_working_evidence":snap(g,np.searchsorted(t,first_working)) if first_working is not None else None,
            "peak_I_A":float(raw_peak),"peak_I_s":float(raw_time),"peak_I_on_FOC_A":float(np.max(g["iphys"])),
            "peak_I_snapshot":snap(g,int(np.argmin(abs(t-raw_time)))),
            "over441_series_with_10ms_gap":over_groups,
            "peak_final_ref_A":float(np.max(g["idq_ref"])),"I_ch_A":float(ich),"tracking":err_grid,
            "native_duration_s":{k:g[k] for k in ("nativeOver420Total","nativeOver420Longest","nativeOver441Total","nativeOver441Longest") if k in g},
            "command_min_equivalent_d_A":float(np.min(g["cmd"])/NOMINAL[1]) if "cmd" in g else None,
            "minimum_d_reference_A":float(np.min(g["idref"])),
            "maximum_profile_deviation":{k:g.get(k) for k in ("speedProfileError","qProfileError")},
            "worst_current_error":snap(g,idx),"max_abs_em_Nm":peak(g["em"],t,after)[0],
            "target":target_metrics,
            "voltage_peak_V":float(g["umag"].max()),"voltage_peak_s":float(t[np.argmax(g["umag"])]),
            "voltage_poststart_peak_V":peak(g["umag"],t,after)[0],
            "voltage_poststart_peak_s":peak(g["umag"],t,after)[1],
            "voltage_limit_V":float(umax),"rms_em_Nm":rms(g["em"][after]),"max_external_minus_terminal_q_A":float(np.max(g["cap"][after])),
            "event_windows":timeline,"observations":events,"segments":stage}


def reference_key(c):
    return (c["model"],tuple(c["estimates"]),float(c["vdc"]),float(c["stop"]),
            *[tuple(np.asarray(c[k],dtype=float)) for k in ("speed_t","speed_v","q_t","q_v")])


def get_ref_map(cases):
    refs={}
    for c in cases:
        if not any(c["errors"]):
            refs.setdefault(reference_key(c),c["id"])
    mapping={c["id"]:refs.get(reference_key(c)) for c in cases}
    for c in cases:
        if "reference" in c and c["reference"] != mapping[c["id"]]:
            raise ValueError(f"{c['id']}: invalid reference")
    return mapping


def compare_same_profile(g,ref,c):
    if not np.allclose(g["t"],ref["t"],rtol=0,atol=5e-9):
        raise ValueError(f"{c['id']}: nominal grid differs")
    speed_error=float(np.max(abs(g["w"]-ref["w"])))
    q_error=float(np.max(abs(g["qext"]-ref["qext"])))
    if speed_error > .01 or q_error > .1:
        raise ValueError(f"{c['id']}: inputs differ from nominal by {speed_error} rad/s or {q_error} A")
    ok = g["t"]>=START
    diff = {f"{k}_rms_delta":rms((g[k]-ref[k])[ok]) for k in ("iq","id","eq","ed","torque","em")}
    diff["speed_max_delta"] = speed_error
    diff["qext_max_delta"] = q_error
    return diff


def draw_line(ax,t,y,color,label,ls="-",lw=1.35):
    # Keep both extrema in each horizontal bin, in time order.
    limit = 1200
    if len(y)>limit*2:
        step = int(np.ceil(len(y)/limit))
        count = len(y)//step
        frame = y[:count*step].reshape(count,step)
        start = np.arange(count)*step
        indices = np.sort(np.r_[0,start+frame.argmin(axis=1),start+frame.argmax(axis=1),len(y)-1])
        t,y = t[indices],y[indices]
    ax.plot(t,y,ls,color=color,lw=lw,label=label)


def fmt(x,nd=1):
    return f"{x:.{nd}f}".replace(".",",")


def error_caption(c):
    fields = ("Ψ","Ld","Lq","Rs")
    return ", ".join(f"{field} {err*100:+g}%" for field,err in zip(fields,c["errors"]) if err) or "параметры номинальны"


def save_figure(c, g, ref, metrics, path):
    t = g["t"]
    first = metrics["first_evidence_s"]
    times = metrics["event_windows"]
    # Anchor detail to the first sustained tracking event when present.
    severe = [(arr[0][0],arr[0][1]) for k,arr in times.items() if k.startswith(("track_","short_")) or k=="plateau"]
    if severe:
        onset,finish = min(severe)
    elif "over_single" in times or "over_repeat" in times:
        current_times=times.get("over_single",times.get("over_repeat"))
        onset,finish=current_times[0][:2]
    elif "voltage_run" in times:
        onset,finish=times["voltage_run"][0][:2]
    else:
        onset,finish=times["voltage_start"][0][:2]
    x0,x1 = max(0.,onset-.025), min(t[-1],max(onset+.03,min(onset+.25,finish+.02)))
    if set(times)=={"voltage_start"} and finish-onset<.002:
        x0 = max(0.,onset-.00015)
        x1 = min(t[-1],max(onset+.0007,finish+.0002))
    loc = (t>=x0)&(t<=x1)
    fig,axes=plt.subplots(6,2,figsize=(13,12.3),sharex="col",layout="constrained")
    nominal = not any(c["errors"])
    axes[0,0].set_title("Весь сценарий")
    occasion="Рабочее событие в эталоне" if metrics["id"]!=c["id"] else "Участок события"
    axes[0,1].set_title(f"{occasion}, {fmt(x0,3)}–{fmt(x1,3)} с")
    for col,sel in enumerate((slice(None),loc)):
        x=t[sel]
        for row, (field,term,name) in enumerate((("iq","iqref","Ток q, А"),("id","idref","Ток d, А"),
                                                  ("torque","mref","Момент, Н·м"),("iphys",None,"Модуль тока, А"),
                                                  ("bq",None,"Полуширина Bq, В"),("u_pct",None,"Модуль u, % предела"))):
            ax=axes[row,col]
            if not nominal:
                draw_line(ax,x,ref[field][sel],BLUE,"Эталон",lw=1.6)
            draw_line(ax,x,g[field][sel],ORANGE,"Опыт = эталон" if nominal else "Опыт")
            if term:
                draw_line(ax,x,g[term][sel],GRAY,"Доступное задание","--",.95)
            if row==0:
                draw_line(ax,x,g["qext"][sel],"#5b8654","Внешний запрос",":",.85)
            if row==3:
                ax.axhline(441,ls="--",color=GRAY,lw=.9,label="441 А")
                ax.axhline(420,ls=":",color=GRAY,lw=.8,label="420 А")
            if row==4:
                draw_line(ax,x,g["uq"][sel],"#765499","Выдано uq",":",1.05)
            if row==5:
                ax.axhline(100,color=GRAY,ls="--",lw=.9,label="Предел напряжения")
                if "term_pct" in g:
                    draw_line(ax,x,g["term_pct"][sel],"#267455","На зажимах машины",":",1.)
            if first is not None:
                ax.axvline(onset,color="#80633e",lw=.7,ls=":",alpha=.85)
            ax.grid(alpha=.21)
            if col==0:
                ax.set_ylabel(name)
                ax.legend(loc="best",fontsize=7,ncol=2)
        axes[-1,col].set_xlabel("Время, с")
    est="/".join("E" if e else "C" for e in c["estimates"])
    fig.suptitle(f"{c['model']} · {c['profile']} · {est} · {c['vdc']:g} В\n{error_caption(c)}"
                 + (" · этот прогон служит эталоном" if nominal else " · эталон при нулевых ошибках"))
    path.parent.mkdir(parents=True,exist_ok=True)
    fig.savefig(path,dpi=120)
    plt.close(fig)


def duration(m,k):
    event=m["observations"][k]["longest"]
    return event[2] if event else 0.


def keys_for_selection(m):
    v=m["target"]
    return (max(v["eq_longest_gt100_s"],v["ed_longest_gt100_s"]),v["steady_error_longest_s"],
            max(0.,v["peak_I_A"]-441),v["eq_rms_A"],v["ed_rms_A"])


def dump(path,data):
    temp=path.with_suffix(f".{os.getpid()}.tmp")
    temp.write_text(json.dumps(data,ensure_ascii=False,indent=1,allow_nan=False)+"\n")
    temp.replace(path)


def write_index(metrics):
    cases=sorted(metrics.values(),key=lambda m:(m["profile"],m["model"],m["id"]))
    rows=["# Условия проявления сбоев", "",
          "Для каждого случая указан эталон той же модели при нулевых ошибках машины, с той же шиной, оценщиками и внешними заданиями. На эталонной осциллограмме отдельно показаны фактические и заданные величины. Обозначения C и E соответствуют константе и оценке для Ψ и Lq в этом порядке.","",
          "| Прогон и осциллограмма | Эталон | Первый эпизод после 50 мс либо пуск, с | Условия и наблюдение |",
          "|---|---|---:|---|"]
    for m in cases:
        if not m["flags"]:
            continue
        case=m["id"]
        s=m.get("first_working_evidence") or m["first_evidence"]
        label=m["plot"] if m.get("plot") else None
        link=f"[{case}](../../../img/control_fixes/qs_validation_20261119/{label})" if label else case
        note=", ".join(LABELS[f] for f in m["flags"])
        key_current=[x for x in ("track_q","track_d","plateau","short_q","short_d","over_repeat","over_single") if x in m["flags"]]
        if key_current:
            sig=min(key_current,key=lambda key:m["event_windows"][key][0][0])
            a,b,_=m["event_windows"][sig][0]
            detail=f" Первый отмеченный токовый эпизод длился с {fmt(a,5)} по {fmt(b,5)} с. "
            worst=m["comparison_at_event"]["worst_tracking"]
            act,nom=worst["case"],worst["nominal"]
            detail+=(f"В {fmt(act['t'],5)} с при наихудшем слежении ошибки d/q составили {fmt(act['ed'])}/{fmt(act['eq'])} А"
                     f" (эталон {fmt(nom['ed'])}/{fmt(nom['eq'])} А), остаток q-напряжения {fmt(act['bq'])} В.")
        else:
            detail=""
        if "over_repeat" in m["flags"] or "over_single" in m["flags"]:
            o=m["observations"]["I_over_441"]
            native=m["native_duration_s"]
            total=native.get("nativeOver441Total",o["total_s"])
            duration=native.get("nativeOver441Longest",o["longest"][2] if o["longest"] else 0.)
            detail+=(f" Участков выше 441 А на сетке FOC — {o['count']}, серий с разрывом ≥10 мс — {len(m['over441_series_with_10ms_gap'])}. "
                     f"Суммарная длительность {fmt(1e3*total,3)} мс, наибольшая {fmt(1e3*duration,3)} мс.")
        if "voltage_run" in m["flags"] or "voltage_start" in m["flags"]:
            detail+=(f" Максимум команды {fmt(m['voltage_peak_V'])} В при пределе {fmt(m['voltage_limit_V'])} В"
                     f" (эталон {fmt(m['reference_peak_voltage_V'])} В). После 50 мс максимум {fmt(m['voltage_poststart_peak_V'])} В.")
        suffix=(f"При {fmt(s['w'])} рад/с внешний q {fmt(s['qext'])} А, "
                f"конечное задание q {fmt(s['iqref'])} А, измеренный q {fmt(s['iq'])} А. "
                f"Пик тока за прогон {fmt(m['peak_I_A'])} А (эталон {fmt(m['reference_peak_I_A'])} А)."+detail)
        if m.get("reference_working_event"):
            suffix+=" Увеличено событие эталона после пуска."
        rows.append(f"| {link} | {m['reference']} | {fmt(s['t'],5)} | {note}. {suffix} |")
    improved=[m for m in cases if m.get("reference_only_flags")]
    if improved:
        rows.extend(["","## Эпизоды, которые проявились только в эталоне",""])
        for m in improved:
            note=", ".join(LABELS[f] for f in m["reference_only_flags"])
            rows.append(f"- В эталоне {m['reference']} зарегистрированы следующие признаки — {note}. [Парная осциллограмма {m['id']}](../../../img/control_fixes/qs_validation_20261119/{m['plot']})")
    (HERE/"events.md").write_text("\n".join(rows)+"\n")



def acceleration_detail(cases,results,images,output):
    ids=("T3_acc_neg_F07_cc_440_nom","T3_acc_neg_F07_cc_440_saved","T3_acc_neg_F06_cc_440_nom")
    manifest={c["id"]:c for c in cases}
    if any(k not in manifest or not (results/f"{k}.mat").is_file() for k in ids):
        return
    keys=("t","w","qext","id","idref","iq","iqref","torque","mref","iphys","bq","uq","ud","u_stat")
    file=output/"acc_negative_detail.npz"
    figure=images/"acc_negative_detail.png"
    latest=max([Path(__file__).stat().st_mtime]+[(results/f"{k}.mat").stat().st_mtime for k in ids])
    if file.is_file() and file.stat().st_mtime>latest and figure.is_file() and figure.stat().st_mtime>latest:
        return
    runs=[]
    for k in ids:
        g=read_result(results/f"{k}.mat",manifest[k])
        use=g["t"]>=1.49
        runs.append({a:g[a][use] for a in keys})
    data={f"{name}_{key}":v.astype(np.float64 if key=="t" else np.float32)
          for name,g in zip(("F07_nom","F07_saved","F06_nom"),runs) for key,v in g.items()}
    np.savez_compressed(file,**data)
    equilibrium={}
    for key,g in zip(ids,runs):
        psi,ld,lq,rs=NOMINAL*(1+np.asarray(manifest[key]["errors"]))
        u=g["t"] >= g["t"][-1]-.05
        we=POLE_PAIRS*g["w"][u]
        demf=g["uq"][u]-we*psi
        det=rs**2+we**2*ld*lq
        d=(rs*g["ud"][u]+we*lq*demf)/det
        q=(rs*demf-we*ld*g["ud"][u])/det
        equilibrium[key]={"mean_measured_dq_A":[float(np.mean(g[a][u])) for a in ("id","iq")],
                          "mean_steady_dq_from_issued_voltage_A":[float(d.mean()),float(q.mean())],
                          "rms_difference_dq_A":[rms(d-g["id"][u]),rms(q-g["iq"][u])],
                          "mean_reference_dq_A":[float(np.mean(g[a][u])) for a in ("idref","iqref")],
                          "mean_issued_dq_V":[float(np.mean(g[a][u])) for a in ("ud","uq")],
                          "window_s":[float(g["t"][u][0]),float(g["t"][-1])]}
    dump(output/"acc_negative_equilibrium.json",equilibrium)
    display_runs=[{key[len(name)+1:]:value for key,value in data.items() if key.startswith(name+"_")}
                  for name in ("F07_nom","F07_saved","F06_nom")]
    figure_acceleration(display_runs,figure)


def figure_acceleration(runs,figure):
    nom,saved,comparison=runs
    limit=.98*440/np.sqrt(3)
    palette=("#a64224","#11629a","#2a7762")
    fig,axes=plt.subplots(6,2,figsize=(14.2,12.5),sharex="col",layout="constrained")
    axes[0,0].set_title("Начало срыва при разгоне")
    axes[0,1].set_title("Разгон и полная выдержка на 450 рад/с")
    for col,(left,right) in enumerate(((1.499,1.520),(1.498,nom["t"][-1]))):
        sel=(nom["t"]>=left)&(nom["t"]<=right)
        x=nom["t"][sel]
        for j,(field,ref,unit) in enumerate((("id","idref","Ток d, А"),("iq","iqref","Ток q, А"),
                                          ("torque","mref","Момент, Н·м"),("iphys",None,"Модуль тока, А"),
                                          ("uq","bq","Напряжение q, В"),("u_stat",None,"Требуемое напряжение, В"))):
            ax=axes[j,col]
            if j in (0,1,2,3,5):
                draw_line(ax,x,comparison[field][sel],palette[2],"F06, эталон",":",1.0)
            draw_line(ax,x,saved[field][sel],palette[1],"F07, ошибки",lw=1.25)
            draw_line(ax,x,nom[field][sel],palette[0],"F07, эталон",lw=1.4)
            if ref:
                nlabel="Предел q, эталон" if j==4 else "Задание F07, эталон"
                slabel="Предел q, ошибки" if j==4 else "Задание F07, ошибки"
                draw_line(ax,x,saved[ref][sel],"#698ead",slabel,"--",.95)
                draw_line(ax,x,nom[ref][sel],"#563b44",nlabel,"--",1.0)
            if j==3:
                ax.axhline(420,color=GRAY,lw=.75,ls=":",label="420 А")
                ax.axhline(441,color=GRAY,lw=.85,ls="--",label="441 А")
            if j==5:
                ax.axhline(limit,color=GRAY,ls="--",lw=1.,label="Предел 248,95 В")
            ax.axvline(1.50476,lw=.75,ls=":",color="#726a61")
            if col==1:
                ax.axvline(1.53547,lw=.8,ls=":",color="#726a61")
            ax.grid(alpha=.21)
            if col==0:
                ax.set_ylabel(unit)
            if col==1:
                ax.legend(loc="best",ncols=2,fontsize=7)
        axes[-1,col].set_xlabel("Время, с")
    fig.suptitle("Разгон при −210 А · номинальная F07, F07 с сохранёнными отклонениями и номинальная F06")
    images=figure.parent
    images.mkdir(parents=True,exist_ok=True)
    fig.savefig(figure,dpi=140)
    plt.close(fig)


def overview(cases,metrics,folder):
    # Each matrix cell represents a full run. Empty cells indicate missing numerical results.
    from matplotlib.colors import BoundaryNorm, ListedColormap
    inputs={c["id"]:c for c in cases}
    models=("F06","F07")
    fields=[
        ("Пик физического тока, А",lambda m:m["peak_I_A"],[0,420.1,441,500,650,900,10000]),
        ("Макс. |ошибка d или q|, А",lambda m:max(m["tracking"][k]["peak_A"] for k in ("ed","eq")),
         [0,2,8.4,25,100,250,10000]),
        ("Макс. |u| после 50 мс, % предела",lambda m:100*m["voltage_poststart_peak_V"]/m["voltage_limit_V"],
         [0,100.01,100.4,105,125,200,1e7])]
    names={"T0_saved":"T0  исходный профиль","T1_0":"T1  удержание −210 А",
           "T2_slow":"T2  сброс за 1,9 с","T2_fast":"T2  сброс за 0,1 с",
           "T5_dstop":"T5  упор d (1550 рад/с)","T6_rev":"T6  обратное вращение","T6_fwd":"T6  прямое вращение"}
    names.update({f"T1_{n}":f"T1  фронт {n} А/с" for n in (2100,3150,4200)})
    names.update({f"T3_w{n}":f"T3  полка {n} рад/с" for n in (240,304,450)})
    names.update({"T3_acc_pos":"T3  разгон +210 А","T3_acc_neg":"T3  разгон −210 А",
                  "T3_acc_neg_half":"T3  −210 А, половина ускорения","T3_acc_neg_hold":"T3  −210 А, удержание",
                  "T5_dstop_slow":"T5  упор d, медленный разгон"})
    rowkeys=[]
    rows={}
    paired_rows={(c["profile"],c["vdc"],tuple(c["estimates"])) for c in cases
                 if c.get("fault")=="saved" or (c["profile"].startswith("T5_dstop") and c.get("fault")=="ich_high")}
    for c in cases:
        model, fault = c["model"],c.get("fault")
        if c["profile"] not in names or fault not in ("nom","saved","ich_high"):
            continue
        if fault=="ich_high" and not c["profile"].startswith("T5_dstop"):
            continue
        if c["estimates"] not in ([0,0],[1,1]):
            continue
        row=(c["profile"],c["vdc"],tuple(c["estimates"]))
        if row not in paired_rows:
            continue
        if row not in rowkeys:
            rowkeys.append(row)
        if c["id"] in metrics:
            rows[row,model,0 if fault=="nom" else 1] = metrics[c["id"]]
    if not rowkeys:
        return
    cmap=ListedColormap(["#eef3f3","#ccdfda","#f6e0a7","#f7c172","#ed966f","#d87980"])
    cmap.set_bad("#ffffff")
    labels=[f"{names[p]} · {v:g} В · "+"/".join("E" if b else "C" for b in e) for p,v,e in rowkeys]
    def matrix(xlabels,ylabels,get_value,title,image):
        nrows=len(ylabels)
        fig,axes=plt.subplots(1,3,figsize=(14.8,max(4.5,nrows*.33+1.9)),layout="constrained")
        for i,((panel,func,levels),ax) in enumerate(zip(fields,axes)):
            m=np.full((nrows,len(xlabels)),np.nan)
            for j in range(nrows):
                for k in range(len(xlabels)):
                    sample=get_value(j,k)
                    if sample is not None:
                        m[j,k]=func(sample)
            ax.imshow(m,aspect="auto",cmap=cmap,norm=BoundaryNorm(levels,cmap.N,clip=True))
            for j,k in zip(*np.where(np.isfinite(m))):
                v=m[j,k]
                ax.text(k,j,fmt(v,1),ha="center",va="center",fontsize=8)
            ax.set_xticks(np.arange(len(xlabels)),xlabels,fontsize=8)
            ax.xaxis.tick_top()
            ax.set_yticks(np.arange(nrows),ylabels if i==0 else [""]*nrows,fontsize=8)
            ax.tick_params(length=0)
            ax.set_xticks(np.arange(-.5,len(xlabels),1),minor=True)
            ax.set_yticks(np.arange(-.5,nrows,1),minor=True)
            ax.grid(which="minor",color="white",lw=1.3)
            ax.tick_params(which="minor",length=0)
            ax.set_title(panel,fontsize=10,pad=8)
        fig.suptitle(title,fontsize=13)
        folder.mkdir(parents=True,exist_ok=True)
        fig.savefig(folder/image,dpi=145)
        plt.close(fig)
    matrix(["F06 N","F06 Δ","F07 N","F07 Δ"],labels,
           lambda j,k:rows.get((rowkeys[j],models[k//2],k%2)),
           "Измерения по режимам · N — номинальный объект, Δ — объект с отклонениями","matrix.png")
    # The selected T4 profile can differ between models.
    factors=("nom","psim20","psip20","ldm20","ldp20","lqm20","lqp20","rsm20","rsp20","ich_low","ich_high")
    factor_names=["Номинал","Ψ −20%","Ψ +20%","Ld −20%","Ld +20%","Lq −20%","Lq +20%","Rs −20%","Rs +20%",
                  "Ψ −20%, Ld +20%","Ψ +20%, Ld −20%"]
    selections=[]
    for c in cases:
        if c.get("fault")=="psim20":
            job=(c["model"],c["profile"])
            if job not in selections: selections.append(job)
    selections.sort(key=lambda x:(x[1],x[0]))
    if selections:
        by_factor={}
        for key,m in metrics.items():
            c=inputs[key]
            if (c["model"],c["profile"]) in selections and c["vdc"]==440 and c["estimates"]==[0,0]:
                by_factor[c["model"],c["profile"],c.get("fault")]=m
        headers=[m+" "+p.replace("T3_","").replace("acc_neg","−210 A") for m,p in selections]
        matrix(headers,factor_names,lambda j,k:by_factor.get((*selections[k],factors[j])),
               "Влияние одиночных отклонений и сдвига характеристического тока при C/C","matrix_t4.png")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest",type=Path,default=WORK/"manifest.json")
    p.add_argument("--results",type=Path,default=WORK/"results")
    p.add_argument("--output",type=Path,default=HERE)
    p.add_argument("--images",type=Path,default=IMAGES)
    p.add_argument("--detail-only",action="store_true",help="Redraw acceleration detail from the archived window")
    p.add_argument("--partial",action="store_true",help="Process complete results available so far")
    p.add_argument("--no-plots",action="store_true")
    p.add_argument("--cache",type=Path,default=WORK/"analysis_cache")
    p.add_argument("--refresh",action="store_true")
    p.add_argument("--only",nargs="*")
    args=p.parse_args()
    if args.detail_only:
        with np.load(args.output/"acc_negative_detail.npz") as z:
            runs=[{key[len(name)+1:]:z[key] for key in z if key.startswith(name+"_")}
                  for name in ("F07_nom","F07_saved","F06_nom")]
            figure_acceleration(runs,args.images/"acc_negative_detail.png")
        return
    cases=json.loads(args.manifest.read_text())
    ids={c["id"]:c for c in cases}
    if len(ids)!=len(cases):
        raise ValueError("Case IDs must be unique")
    refmap=get_ref_map(cases)
    metrics={}
    selected=[c for c in cases if not args.only or c["id"] in args.only]
    missing=[]
    for c in selected:
        case=c["id"]
        path=args.results/f"{case}.mat"
        refid=refmap[case]
        if not refid or not path.exists() or not (args.results/f"{refid}.mat").exists():
            missing.append(case)
            if args.partial: continue
            raise FileNotFoundError(f"{case}: result or nominal partner {refid} unavailable")
        cached=args.cache/f"{case}.json"
        ref_path=args.results/f"{refid}.mat"
        newest=max(path.stat().st_mtime_ns,ref_path.stat().st_mtime_ns,Path(__file__).stat().st_mtime_ns)
        if cached.is_file() and cached.stat().st_mtime_ns>=newest and not args.refresh:
            m=json.loads(cached.read_text())
            if m.get("analysis_revision")==REVISION and (args.no_plots or (not m["flags"] and not m.get("reference_only_flags")) or (m.get("plot") and (args.images/m["plot"]).is_file())):
                metrics[case]=m
                continue
        g=read_result(path,c)
        m=primary_metrics(g,c)
        m["reference"]=refid
        m["analysis_revision"]=REVISION
        ref=g if case==refid else read_result(args.results/f"{refid}.mat",ids[refid])
        m["vs_reference"]=compare_same_profile(g,ref,c)
        m["reference_peak_I_A"]=float(ref.get("peakI",np.max(ref["iphys"])))
        m["reference_peak_voltage_V"]=float(np.max(ref["umag"]))
        snapshots={}
        for tag, time in (("peak_current",m["peak_I_s"]),("worst_tracking",m["worst_current_error"]["t"]),
                          ("peak_voltage",m["voltage_peak_s"]),("peak_voltage_after_start",m["voltage_poststart_peak_s"])):
            i=int(np.argmin(abs(g["t"]-time)))
            snapshots[tag]={"case":snap(g,i),"nominal":snap(ref,i)}
        m["comparison_at_event"]=snapshots
        anchor=m
        if case!=refid and not (set(m["flags"])-{"voltage_start"}):
            mr=metrics.get(refid)
            if mr is None:
                mr=primary_metrics(ref,ids[refid])
            if mr["flags"] and not m["flags"]:
                m["reference_only_flags"]=mr["flags"]
                anchor=mr
            elif set(mr["flags"])-{"voltage_start"}:
                m["reference_working_event"]=True
                anchor=mr
        if anchor["flags"] and not args.no_plots:
            m["plot"]=f"{case}.png"
            save_figure(c,g,ref,anchor,args.images/m["plot"])
        args.cache.mkdir(parents=True,exist_ok=True)
        dump(cached,m)
        metrics[case]=m
    args.output.mkdir(parents=True,exist_ok=True)
    dump(args.output/"metrics.json",metrics)
    eligible=[m for m in metrics.values() if m["profile"].upper().startswith(("T1","T2","T3"))
              and m["vdc"] == 440 and m["estimates"] == [0,0]]
    ranked=sorted(eligible,key=keys_for_selection,reverse=True)
    dump(args.output/"coverage.json",{"expected":len(selected),"complete":len(metrics),"missing":missing,
                                      "flags":dict(Counter(f for m in metrics.values() for f in m["flags"])),
                                      "T1_T3_rank_by_tracking_then_peak":[m["id"] for m in ranked]})
    if args.output==HERE and not args.no_plots:
        write_index(metrics)
        overview(cases,metrics,args.images)
        acceleration_detail(cases,args.results,args.images,args.output)
    for m in ranked[:5]:
        print(m["id"],keys_for_selection(m))
    print("complete",len(metrics),"/",len(selected),"with flags",sum(bool(m["flags"]) for m in metrics.values()))


if __name__=="__main__":
    main()
