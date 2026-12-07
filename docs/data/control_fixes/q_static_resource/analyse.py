"""Test directional q-headroom criteria on independently initialized positive and negative stairs."""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.io import loadmat

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
RESULTS = ROOT / "tmp/q_static_resource/results"
FIGURE = ROOT / "docs/img/control_fixes/q_static_resource/plateaus.png"
WINDOW = .050
I_TOL, V_TOL, D_TOL = 2., 1., 8.4
VARS = "t w wcmd qext qfiltered id iq idref iqref ud uq bq uqreq umax torque caseJSON configJSON".split()


def mean(x):
    return float(np.mean(x, dtype=np.float64))


def measure(case):
    data = loadmat(RESULTS / (case["id"] + ".mat"), variable_names=VARS, simplify_cells=True)
    if json.loads(data["caseJSON"]) != case:
        raise ValueError(f"Mismatched scenario: {case['id']}")
    cfg = json.loads(data["configJSON"])
    t = data["t"]
    if abs(t[-1] - case["stop"]) > 1.1e-5:
        raise ValueError(f"Incomplete record: {case['id']}")
    rows = []
    for i, (a, b) in enumerate(zip(case["q_t"], case["q_t"][1:])):
        q0, q1 = case["q_v"][i:i + 2]
        if q1 != q0 or b - a < WINDOW:
            continue
        # One 50 ms half-open window on the settled end of each hold.
        left, right = np.searchsorted(t, [b - WINDOW - 1e-9, b - 1e-9])
        d = {k: data[k][left:right].astype(float) for k in VARS if k not in ("caseJSON", "configJSON")}
        assert np.max(abs(d["w"] - 450)) < .01 and np.max(abs(d["qext"] - q0)) < .01
        e = d["iqref"] - d["iq"]
        ed_abs = abs(d["idref"] - d["id"])
        u_clip = d["uqreq"] - d["uq"]
        sign = np.sign(q0)
        # Controller-side normal. No Lq estimate enters this direction.
        omega = cfg["PolePairs"] * d["w"]
        Xd = omega * cfg["Ld"]
        H = np.hypot(Xd, cfg["Rs"])
        proj = (-Xd*d["ud"] + cfg["Rs"]*d["uq"]) / H
        row = {"case": case["id"], "start": round(b - WINDOW, 6), "end_exclusive": b,
               "samples": int(right-left), "q_external_A": q0,
               "q_filtered_A": mean(d["qfiltered"]), "q_ref_A": mean(d["iqref"]),
               "q_actual_A": mean(d["iq"]), "iq_error_mean_A": mean(e),
               "q_error_abs_mean_A": mean(abs(e)), "d_ref_A": mean(d["idref"]),
               "d_actual_A": mean(d["id"]), "d_error_abs_mean_A": mean(ed_abs),
               "uq_req_V": mean(d["uqreq"]), "uq_V": mean(d["uq"]),
               "ud_V": mean(d["ud"]), "u_mag_V": mean(np.hypot(d["ud"], d["uq"])),
               "bq_V": mean(d["bq"]), "clip_uq_V": mean(u_clip), "torque_Nm": mean(d["torque"]),
               "d_lost": mean(ed_abs) >= D_TOL}
        if sign:
            head = d["umax"] - sign*proj
            axis_head = d["bq"] - sign*d["uq"]
            # Physical steady-state benchmark for this case. Verify current-circle feasibility of the voltage extremum.
            psi, ld, lq, rs = np.array([cfg["Psi"], cfg["Ld"], cfg["Lq"], cfg["Rs"]]) * (1 + np.array(case["errors"]))
            det = rs*rs + omega*omega*ld*lq
            Htrue = np.hypot(omega*ld, rs)
            target_ud = -sign*d["umax"]*omega*ld/Htrue
            target_uq = sign*d["umax"]*rs/Htrue
            ideal_q = (-omega*ld*target_ud + rs*(target_uq-omega*psi))/det
            ideal_d = (rs*target_ud + omega*lq*(target_uq-omega*psi))/det
            assert np.max(np.hypot(ideal_d, ideal_q)) < cfg["Is_max"]
            excess = mean(sign*(d["iqref"]-ideal_q))
            row.update(ideal_q_tip_A=mean(ideal_q), ideal_excess_A=excess,
                       signed_current_error_A=mean(sign*e), proj_head_V=mean(head),
                       proj_head_min_V=float(np.min(head)), proj_head_max_V=float(np.max(head)),
                       axis_head_V=mean(axis_head), signed_uq_clip_V=mean(sign*u_clip),
                       tracking_within_2A=mean(abs(e)) <= I_TOL,
                       static_limit_by_projection=mean(sign*e)>I_TOL and mean(head)<V_TOL and not row["d_lost"],
                       static_limit_by_q_clip=mean(sign*e)>I_TOL and mean(sign*u_clip)>V_TOL and not row["d_lost"])
        rows.append(row)
    return rows


def plot(rows):
    fig, axes = plt.subplots(2, 2, figsize=(12.4, 6.3), sharex="col", sharey="row", layout="constrained")
    colors = {"nom": "#286886", "lqp20": "#aa4832"}
    for j, name in enumerate(("pos", "neg")):
        sign = 1 if name == "pos" else -1
        axes[0,j].set_title("Положительный запрос" if sign==1 else "Отрицательный запрос")
        for machine, color in colors.items():
            r = [v for v in rows if v["case"] == f"q_{name}_{machine}"]
            q0 = [v["q_external_A"] for v in r]
            x = np.arange(len(r))
            suffix = "номинал" if machine=="nom" else "Lq +20%"
            axes[0,j].plot(x, [v["q_actual_A"] for v in r], color=color, marker="o", ms=4, label="Ток, " + suffix)
            axes[0,j].plot(x, [v["q_ref_A"] for v in r], color=color, ls=":", label="Задание, " + suffix)
            head = [v.get("proj_head_V",np.nan) for v in r]
            axes[1,j].plot(x, head, color=color, marker="o", ms=4, label=suffix)
            for idx, v in enumerate(r):
                if v.get("static_limit_by_projection"):
                    axes[1,j].scatter(idx, head[idx], s=105, facecolors="none", edgecolors=color, linewidths=1.7)
                if v["d_lost"]:
                    axes[0,j].scatter(idx, v["q_actual_A"], s=85, marker="x", color="#372b24", linewidths=1.5)
        axes[1,j].set_xticks(x, [str(q) for q in q0])
        axes[1,j].set_xlabel("Полки внешнего запроса q, А")
        axes[1,j].axhline(V_TOL, color="#687178", ls="--", lw=1, label="Порог 1 В")
        axes[1,j].set_yscale("symlog", linthresh=1)
        axes[1,j].set_yticks([0, 1, 10, 50, 200], ["0", "1", "10", "50", "200"])
        for ax in axes[:,j]:
            ax.grid(axis="y", alpha=.25)
    axes[0,0].set_ylabel("Конечное задание и ток q, А")
    axes[1,0].set_ylabel("Запас по проекции напряжения, В")
    axes[0,0].legend(fontsize=8, loc="lower left", ncol=2)
    axes[1,0].legend(fontsize=8, loc="upper right")
    fig.suptitle("Ресурс оси q на установившихся полках при 450 рад/с\n"
                 "Средние за 50 мс. Кольцо — признак недобора q, крест — ошибка d выше порога.", fontsize=13)
    FIGURE.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGURE, dpi=145)
    plt.close(fig)


def negative_entry():
    """Audit the order of loss of headroom, d tracking and q tracking on the slow negative ramp."""
    d = loadmat(RESULTS / "q_neg_lqp20.mat", simplify_cells=True, variable_names=VARS)
    cfg = json.loads(d["configJSON"])
    case = json.loads(d["caseJSON"])
    i = next(i for i, (a, b) in enumerate(zip(case["q_v"], case["q_v"][1:])) if a == -135 and b == -145)
    start, end = case["q_t"][i], case["q_t"][i+2]
    t = d["t"]
    x = cfg["Ld"]*cfg["PolePairs"]*d["w"].astype(float)
    projected_head = d["umax"]+(-x*d["ud"] + cfg["Rs"]*d["uq"])/np.hypot(x,cfg["Rs"])
    current_error = d["iq"]-d["iqref"]
    d_error = abs(d["idref"]-d["id"])
    mask = (t >= start) & (t < end)
    def first(predicate):
        hit = np.flatnonzero(mask & predicate)
        return float(t[hit[0]]) if len(hit) else None

    audit = {"interval_s": [start,end], "first_head_below_1V_s": first(projected_head < V_TOL),
             "first_d_error_above_8p4A_s": first(d_error >= D_TOL),
             "first_signed_q_shortfall_above_2A_s": first(current_error > I_TOL), "windows":[]}
    dt = t[1]-t[0]
    for ms in (.01,.1,1,2,5,10,20,50):
        n = round(ms*1e-3/dt)
        def trailing(y):
            integ = np.cumsum(np.r_[0.,y],dtype=float)
            return (integ[n:]-integ[:-n])/n
        qualify = (mask[n-1:] & (trailing(projected_head) < V_TOL)
                   & (trailing(current_error) > I_TOL) & (trailing(d_error) < D_TOL))
        audit["windows"].append({"trailing_ms":ms,"qualifying_ticks":int(np.sum(qualify))})
    return audit


def main():
    cases = json.loads((HERE / "manifest.json").read_text())
    rows = [r for case in cases for r in measure(case)]
    plot(rows)
    qualified = [r for r in rows if "ideal_excess_A" in r and not r["d_lost"]]
    confusion = {
        "qualified_nonzero_holds": len(qualified),
        "hits_beyond_physical_tip_by_more_than_2A": sum(
            r["ideal_excess_A"] > I_TOL and r["static_limit_by_projection"] for r in qualified),
        "misses_beyond_physical_tip_by_more_than_2A": sum(
            r["ideal_excess_A"] > I_TOL and not r["static_limit_by_projection"] for r in qualified),
        "detections_inside_physical_2A_tolerance": sum(
            r["ideal_excess_A"] <= I_TOL and r["static_limit_by_projection"] for r in qualified),
        "within_band_beyond_physical_tip_but_not_detected": [
            [r["case"],r["q_external_A"]] for r in qualified
            if 0 < r["ideal_excess_A"] <= I_TOL and not r["static_limit_by_projection"]],
        "nonzero_holds_excluded_d_lost": [
            [r["case"],r["q_external_A"]] for r in rows if r["q_external_A"] and r["d_lost"]],
    }
    out = {"negative_entry":negative_entry(), "conditional_confusion": confusion, "window_s": WINDOW, "current_error_A": I_TOL, "voltage_tolerance_V": V_TOL,
           "d_tracking_tolerance_A": D_TOL, "cases": [c["id"] for c in cases], "rows": rows}
    (HERE / "plateaus.json").write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")
    for v in rows:
        print(v["case"], v["q_external_A"], *[f"{v[k]:.2f}" if k in v else "—" for k in
              ["q_ref_A","q_actual_A","signed_current_error_A","proj_head_V","axis_head_V","d_error_abs_mean_A",
               "ideal_excess_A"]], v.get("static_limit_by_projection"),v["d_lost"])


if __name__ == "__main__":
    main()
