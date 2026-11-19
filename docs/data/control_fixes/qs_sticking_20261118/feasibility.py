"""Стационарная достижимость конечных заданий и равновесие при текущей команде напряжения."""
import json
from pathlib import Path

import numpy as np
from scipy.io import loadmat
from scipy.optimize import brentq


HERE = Path(__file__).resolve().parent
WORK = HERE.parents[3] / "tmp/qs_sticking_20261118/F06"
TIMES = (2.10, 2.15, 2.30, 2.50, 2.60, 2.625, 2.80, 3.00)


def feasible_id_interval(u_limit, norm_a_sq, center, umin_unconstrained_sq, radius):
    """Пересечение по id эллипса напряжения, токового круга и id ≤ 0."""
    delta_sq = u_limit**2 - umin_unconstrained_sq
    if delta_sq < -1e-7:
        return None
    half_width = np.sqrt(max(delta_sq, 0.0) / norm_a_sq)
    lower = max(center - half_width, -radius)
    upper = min(center + half_width, 0.0)
    return [lower, upper] if lower <= upper + 1e-9 else None


def evaluate(cfg, data):
    rs = cfg["Rs"] * (1 + cfg["deltaRs"])
    ld = cfg["Ld"] * (1 + cfg["deltaLd"])
    lq = cfg["Lq"] * (1 + cfg["deltaLq"])
    psi = cfg["Psi"] * (1 + cfg["deltaPsi"])
    ufw = cfg["VDC"] * cfg["mFW"] / np.sqrt(3)
    umax = cfg["VDC"] * cfg["mMaxCurrent"] / np.sqrt(3)
    t = data["ref"]["t"]
    dref, qref = data["ref"]["y"].T
    i_max = cfg["Is_max"]
    assert np.max(np.hypot(dref, qref)) < i_max + 1e-8
    wm = np.interp(t, data["speed"]["t"], data["speed"]["y"])
    we = wm * cfg["PolePairs"]
    for name in ("ud", "uq", "id", "iq"):
        assert np.array_equal(t, data[name]["t"])
    ud, uq, d, q = [data[n]["y"] for n in ("ud", "uq", "id", "iq")]
    # При фиксированном iq вектор напряжения есть a*id+c.
    ad = rs
    aq = we * ld
    cd = -we * lq * qref
    cq = rs * qref + we * psi
    ureq = np.hypot(ad * dref + cd, aq * dref + cq)
    norm_a_sq = ad**2 + aq**2
    center = -(ad * cd + aq * cq) / norm_a_sq
    radius = np.sqrt(np.maximum(i_max**2 - qref**2, 0.0))
    best_id = np.clip(center, -radius, 0.0)
    umin = np.hypot(ad * best_id + cd, aq * best_id + cq)
    # Это напряжение понадобилось бы машине при идеальном движении по заданиям.
    dref_slope, qref_slope = np.gradient(dref, t), np.gradient(qref, t)

    samples = []
    for point in TIMES:
        k = int(np.argmin(np.abs(t - point)))
        assert abs(t[k] - point) < 1e-10
        true_min_sq = (ad * center[k] + cd[k])**2 + (aq[k] * center[k] + cq[k])**2

        def interval(ulimit):
            return feasible_id_interval(ulimit, norm_a_sq[k], center[k], true_min_sq, radius[k])

        def best_u_for_q(iq):
            c = np.array([-we[k] * lq * iq, rs * iq + we[k] * psi])
            a = np.array([rs, aq[k]])
            radius_q = np.sqrt(max(i_max**2 - iq**2, 0.0))
            optimum = np.clip(-a.dot(c) / norm_a_sq[k], -radius_q, 0.0)
            return np.linalg.norm(a * optimum + c)

        # Нулевая q-команда достижима на этих срезах. Проекция выпуклой
        # допустимой области на ось q — отрезок.
        assert best_u_for_q(0) < umax
        permitted_q = []
        for endpoint in (-i_max, i_max):
            if best_u_for_q(endpoint) > umax:
                bounds = sorted([endpoint, 0.0])
                endpoint = brentq(lambda trial: best_u_for_q(trial) - umax, *bounds)
            permitted_q.append(endpoint)

        # Равновесие RL при замороженных скорости и постлимитном напряжении.
        matrix = [[rs, -we[k] * lq], [we[k] * ld, rs]]
        equilibrium = np.linalg.solve(matrix, [ud[k], uq[k] - we[k] * psi])
        samples.append(dict(
            t_s=point, wm_rad_s=wm[k], ref_A=[dref[k], qref[k]],
            Uss_dq_for_ref_V=[ad*dref[k] + cd[k], aq[k]*dref[k] + cq[k]],
            Uss_for_ref_V=ureq[k], min_Uss_for_same_q_V=umin[k],
            dUss_dId_at_ref_V_per_A=(dref[k] - center[k]) * norm_a_sq[k] / ureq[k],
            ref_derivative_A_per_s=[dref_slope[k], qref_slope[k]],
            U_for_tracking_with_ref_derivatives_V=np.hypot(
                ad*dref[k] + cd[k] + ld*dref_slope[k], aq[k]*dref[k] + cq[k] + lq*qref_slope[k]),
            full_q_interval_at_Umax_A=permitted_q,
            id_at_min_Uss_A=best_id[k], id_interval_for_q_at_UFW_A=interval(ufw),
            id_interval_for_q_at_Umax_A=interval(umax),
            measured_dq_A=[d[k], q[k]], limited_dq_V=[ud[k], uq[k]],
            static_equilibrium_at_limited_U_A=equilibrium.tolist(),
        ))

    window = (t >= 2.1) & (t < 3.0)
    return dict(source_SHA256=cfg["sourceSHA256"], machine=dict(Rs_Ohm=rs, Ld_H=ld, Lq_H=lq, Psi_Wb=psi),
                UFW_V=ufw, Umax_V=umax, Ismax_A=i_max, samples=samples,
                window_s=[2.1, 3.0], window_controller_samples=int(np.sum(window)),
                fraction_ref_pair_above_UFW=float(np.mean(ureq[window] > ufw + 1e-6)),
                fraction_ref_pair_above_Umax=float(np.mean(ureq[window] > umax + 1e-6)),
                fraction_same_q_feasible_at_UFW=float(np.mean(umin[window] < ufw + 1e-6)),
                fraction_same_q_feasible_at_Umax=float(np.mean(umin[window] < umax + 1e-6)),
                method="True plant parameters, stationary at each FOC sample. Id constrained "
                       "to [-sqrt(Ismax^2-Iqref^2),0]. Speed interpolated on FOC sample times. "
                       "Uss and feasibility omit dI/dt. An extra diagnostic adds L*dIref/dt "
                       "using a centered difference on the FOC grid. Post-limit Ud/Uq are command voltages.")


if __name__ == "__main__":
    config = json.loads((WORK / "config.json").read_text())
    trace = loadmat(WORK / "raw_work.mat", simplify_cells=True)["data"]
    result = evaluate(config, trace)
    (HERE / "feasibility.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
