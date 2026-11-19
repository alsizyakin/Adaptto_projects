"""T5 and T6 interval measurements and steady-state iq=0 feasibility for both drives."""
import json
import math
from pathlib import Path

import numpy as np
from scipy.io import loadmat

DATA = Path(__file__).resolve().parent
ROOT = DATA.parents[3]
WORK = ROOT / "tmp/qs_validation_20261119/results"
PARAMETERS = (0.1024, 0.00031, 0.000305, 0.02)
IMAX = 420.
U_CIRCLE = 0.98 * 440. / math.sqrt(3.)
U_PWM = 0.99 * 440. / math.sqrt(3.)
U_FW = 0.95 * 440. / math.sqrt(3.)


def physical_config(case):
    return np.array(PARAMETERS) * (1 + np.array(case["errors"]))


def steady_d(w, voltage, param):
    """Weakening i_d on the root nearest zero, with i_q=0, including Rs."""
    psi, ld, _, rs = param
    omega = 11*w
    a = rs**2 + (omega*ld)**2
    b = 2*omega**2*ld*psi
    c = (omega*psi)**2-voltage**2
    discriminant = b*b-4*a*c
    if discriminant < 0:
        return None
    return min(0., (-b+math.sqrt(discriminant))/(2*a))


def iq0_limit(voltage, param):
    psi, ld, _, rs = param
    if psi <= IMAX*ld:
        return None  # |id|=Ich is allowed, and Rs*Ich is below the budget.
    return math.sqrt(voltage**2-(rs*IMAX)**2)/(11*(psi-ld*IMAX))


def duration(t, condition):
    return float(np.sum(np.diff(t)*condition[:-1]))


def first(t, condition):
    ii = np.flatnonzero(condition)
    return float(t[ii[0]]) if ii.size else None


def inside_for_10ms(t, cond, start):
    good = cond & (t >= start)
    edges = np.diff(np.r_[False,good,False].astype(np.int8))
    for begin, end in zip(np.flatnonzero(edges==1), np.flatnonzero(edges==-1)):
        if t[min(end,len(t)-1)]-t[begin] >= 0.01-1e-10:
            return float(t[begin])
    return None


def after(t, baseline, cond, active):
    """Release of the clamp spanning the threshold. Zero lag when already free."""
    if baseline is None:
        return None
    i = int(np.searchsorted(t,baseline))
    if not active[i]:
        return 0.
    t_exit = first(t, (t>=baseline) & cond)
    return None if t_exit is None else t_exit-baseline


def silent_plateau(x, lo, hi):
    mask=(x["t"]>=lo) & (x["t"]<hi)
    chosen=["idref","id","iqref","iq","w","torque","ud","uq","bq","enorm","umag"]
    m={key:float(x[key][mask].mean(dtype=np.float64)) for key in chosen}
    m["Tmin_Nm"]=float(x["torque"][mask].min())
    m["Tmax_Nm"]=float(x["torque"][mask].max())
    m["P_W"]=float(np.mean(x["torque"][mask]*x["w"][mask],dtype=np.float64))
    m["eq_abs_max_A"]=float(np.max(abs(x["iq"][mask]-x["iqref"][mask])))
    m["qext_mean_A"]=float(np.mean(x["qext"][mask]))
    return m


def analyse5(x, c):
    p=physical_config(c)
    t=x["t"]; w=x["w"]
    dref=x["idref"]
    raw=x["cmd"]/PARAMETERS[1]
    hard=dref<=-419.99
    hidden=raw < -420.01
    errgood=(abs(x["iqref"]-x["iq"])<=8.4)&(abs(dref-x["id"])<=8.4)
    crit=iq0_limit(U_CIRCLE,p)
    fwcrit=iq0_limit(U_FW,p)
    speed=np.asarray(c['speed_v']); knots=np.asarray(c['speed_t']); plateau_idx=np.flatnonzero(speed==max(speed))
    hold_begin, brake_begin = knots[plateau_idx[0]],knots[plateau_idx[-1]]
    low_begin = knots[-2]
    descend=t>=brake_begin
    t_feas=first(t,descend & (w<=crit)) if crit is not None else None
    t_fw_feas=first(t,descend & (w<=fwcrit)) if fwcrit is not None else None
    recovery_start=t_feas if t_feas is not None else brake_begin
    w304=first(t,descend & (w<=304.1))
    track=inside_for_10ms(t,errgood,recovery_start)
    hit_floor=x["ufw"].astype(float)**2-x["ud"].astype(float)**2<=9.0
    m={"w_boundary_control":crit,"w_boundary_PWM":iq0_limit(U_PWM,p),"w_boundary_FW":fwcrit,
       "w_feas_time":t_feas,"w_FW_feas_time":t_fw_feas,"w304_time":w304,
       "id_feasible_near_zero_1550":steady_d(1550,U_CIRCLE,p),
       "id_feasible_near_zero_304":steady_d(304,U_CIRCLE,p),
       "dref_min":float(dref.min()),"cmd_over_Ld_min":float(raw.min()),
       "hard_s":duration(t,hard),"hard_first_s":first(t,hard),"hard_last_s":float(t[hard][-1]) if np.any(hard) else None,
       "hidden_s":duration(t,hidden),"hidden_first_s":first(t,hidden),
       "lag_hard_after_boundary_s":after(t,t_feas,~hard,hard),
       "lag_hidden_after_boundary_s":after(t,t_feas,~hidden,hidden),
       "recover_time":track,"recovery_lag_after_boundary":track-recovery_start if track is not None else None,
       "lag_hard_after_304_s":after(t,w304,~hard,hard),
       "w_when_recover":float(w[np.searchsorted(t,track)]) if track is not None else None,
       "floor3_s":duration(t,hit_floor),
       "hard_after_304_s":duration(t,hard & (t>=low_begin)),
       "at_hold":silent_plateau(x,brake_begin-.10,brake_begin-.01),"at_304":silent_plateau(x,c["stop"]-.15,c["stop"]-.01)}
    for ti in [hold_begin,brake_begin-.01,low_begin,c['stop']-.01]+([t_feas] if t_feas else []):
        k=np.searchsorted(t,ti)
        m.setdefault("snapshots",[]).append({"t":float(t[k]), "w":float(w[k]),"idref":float(dref[k]),
            "cmd_over_Ld":float(raw[k]), "id":float(x["id"][k]),"iq":float(x["iq"][k]),
            "enorm":float(x["enorm"][k]),"uq":float(x["uq"][k])})
    return m


def analyse6(x,c):
    p=physical_config(c)
    direction=-1 if c["profile"]=="T6_rev" else 1
    w=direction*300
    m={"i_d_feasible_near_zero_A":steady_d(w,U_CIRCLE,p),
       "i_d_FW_near_zero_A":steady_d(w,U_FW,p),
       "u_i_d_zero_V":abs(p[0]*w*11),
       "zero_start":silent_plateau(x,.55,.64),
       "zero_end":silent_plateau(x,1.34,1.4),
       "motor":silent_plateau(x,.80,.91),
       "generator":silent_plateau(x,1.12,1.23)}
    return m


def draw_t5(profile):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    img=ROOT/"docs/img/control_fixes/qs_validation_20261119"
    fig,axs=plt.subplots(3,2,figsize=(11.6,8.8),sharex=True,sharey="row",layout="constrained")
    for j,model in enumerate(("F06","F07")):
        for suffix,color,label,ls in (("nom","#2266a0","Эталон","-"),
            ("ich_high","#ba4f18","Ψ +20%, Ld −20%","--")):
            x=loadmat(WORK/f"{profile}_{model}_cc_440_{suffix}.mat",simplify_cells=True)
            t=x["t"]
            idx=np.arange(0,len(t),20)
            for ax,key,scale in zip(axs[:,j],("idref","cmd","iq"),(1,1/PARAMETERS[1],1)):
                ax.plot(t[idx],x[key][idx]*scale,color=color,ls=ls,lw=1.5,label=label)
                ax.grid(True,alpha=.20)
            if suffix=="ich_high":
                crit=iq0_limit(U_CIRCLE,physical_config(json.loads(x["caseJSON"])))
                enter=first(t,(t>.1)&(x["w"]>crit))
                leave=first(t,(t>enter)&(x["w"]<=crit))
                for ax in axs[:,j]:
                    ax.axvspan(enter,leave,alpha=.08,color="#aa5218")
                for ax in axs[:2,j]:
                    ax.axhline(-420,color=".3",lw=.8,ls=":")
        axs[0,j].set_title(model)
        axs[0,j].legend(loc="lower left",fontsize=9)
        axs[-1,j].set_xlabel("Время, с")
    for ax,tit in zip(axs[:,0],("Задание d, А","Поток / Ld контроллера, А","Измеренный q, А")): ax.set_ylabel(tit)
    speed_label="пологий вход в ОП" if profile.endswith("slow") else "исходный разгон"
    fig.suptitle(f"T5, {speed_label}. Нулевой запрос q на разгоне до 1550 рад/с и возврате к 304 рад/с",fontsize=13)
    img.mkdir(exist_ok=True,parents=True);fig.savefig(img/("d_axis_recovery_slow.png" if profile.endswith("slow") else "d_axis_recovery.png"),dpi=150)
    plt.close(fig)

def draw_t6():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    out=ROOT/"docs/img/control_fixes/qs_validation_20261119"
    fig,axs=plt.subplots(4,2,figsize=(12,10),sharex=True,sharey="row",layout="constrained")
    for j,model in enumerate(("F06","F07")):
        for fault,col,title,style in (("nom","#2266a0","Эталон","-"),
            ("saved","#ba4f18","Сохранённые ошибки","--")):
            x=loadmat(WORK/f"T6_rev_{model}_cc_440_{fault}.mat",simplify_cells=True)
            k=np.arange(0,len(x["t"]),15);t=x["t"][k]
            if fault=="nom":
                axs[0,j].plot(t,x["qext"][k],color=".4",ls=":",lw=1.15,label="Внешний запрос q")
                axs[2,j].plot(t,x["idref"][k],color=".4",ls=":",lw=1.15,label="Задание d равно 0")
            for ax,key in zip(axs[:,j],("iqref","iq","id","torque")):
                ax.plot(t,x[key][k],color=col,ls=style,lw=1.45,label=title)
                ax.grid(True,alpha=.2)
            if fault=="saved":
                for ax in axs[:,j]: ax.axvspan(.55,.64,alpha=.12,color=".5")
        axs[0,j].set_title(model);axs[0,j].legend(fontsize=8,ncol=2)
        axs[2,j].legend(handles=[axs[2,j].lines[0]],loc="lower left",fontsize=8)
        axs[-1,j].set_xlabel("Время, с")
    for ax,title in zip(axs[:,0],("Задание q, А","Измеренный q, А","Измеренный d, А","Момент, Н·м")): ax.set_ylabel(title)
    fig.suptitle("T6. Выход на −300 рад/с и смена знака запроса q, шина 440 В",fontsize=13)
    fig.savefig(out/"reverse_zero_torque.png",dpi=150);plt.close(fig)

def main():
    manifest=json.loads((WORK.parent/"manifest.json").read_text())
    chosen=[c for c in manifest if c["profile"] in ("T5_dstop","T5_dstop_slow","T6_rev","T6_fwd") or (c["profile"]=="T1_4200" and c["mode"]=="cc" and c["fault"] in ("nom","saved"))]
    result={}
    for c in chosen:
        path=WORK/(c["id"]+".mat")
        if path.is_file():
            x=loadmat(path,simplify_cells=True)
            if c["profile"]=="T1_4200":
                choose=(x["t"]>=1.15)
                result[c["id"]]={"steady":silent_plateau(x,1.40,1.64),
                    "q_error_peak_from_1_15":float(np.max(abs(x["iq"][choose]-x["iqref"][choose]))),
                    "d_error_peak_from_1_15":float(np.max(abs(x["id"][choose]-x["idref"][choose]))),
                    "ufw_V":float(np.median(x["ufw"]))}
            else:
                result[c["id"]]=(analyse5 if c["profile"].startswith("T5_dstop") else analyse6)(x,c)
    for profile in ("T5_dstop", "T5_dstop_slow"):
        if all(f"{profile}_{model}_cc_440_{fault}" in result for model in ("F06","F07") for fault in ("nom","ich_high")):
            draw_t5(profile)
    if sum(k.startswith("T6_rev") for k in result)==4:
        draw_t6()
    if len(result)!=len(chosen):
        print(f"{len(result)} of {len(chosen)} results available")
    (DATA/"limits_and_reverse.json").write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n")


if __name__=="__main__":
    main()
