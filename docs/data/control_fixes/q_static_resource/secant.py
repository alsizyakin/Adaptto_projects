"""Estimate the q interval from two settled current/voltage observations at fixed speed."""
import json
from pathlib import Path

import numpy as np
from scipy.io import loadmat

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parents[3] / "tmp/q_static_resource/results"
WINDOW = .050


def interval(slope, offset, voltage):
    if slope <= 0:
        raise ValueError("A positive slope is required for the voltage projection")
    return [(-voltage - offset) / slope, (voltage - offset) / slope]


def line_through(p0, p1, x_key):
    slope = (p1["projection_V"] - p0["projection_V"]) / (p1[x_key] - p0[x_key])
    return slope, p0["projection_V"] - slope * p0[x_key]


def observe(d, cfg, end):
    mask = (d["t"] >= end - WINDOW) & (d["t"] < end)
    omega = cfg["PolePairs"] * d["w"][mask].astype(float)
    omega_ld = omega * cfg["Ld"]
    projection = (-omega_ld * d["ud"][mask] + cfg["Rs"] * d["uq"][mask]) / np.hypot(
        omega_ld, cfg["Rs"])
    def mean(key):
        return float(np.mean(d[key][mask], dtype=float))
    return {
        "q_ref_A": mean("iqref"), "q_measured_A": mean("iq"),
        "projection_V": float(np.mean(projection)),
        "max_tracking_error_A": float(np.max(np.abs(d["iqref"][mask] - d["iq"][mask]))),
        "q_ripple_std_A": float(np.std(d["iq"][mask], dtype=float)),
        "speed_rad_s": mean("w"), "Umax_V": mean("umax"), "Ufw_V": mean("ufw"),
    }


def analyse(case):
    d = loadmat(RESULTS / (case["id"] + ".mat"), simplify_cells=True, variable_names=[
        "configJSON", "caseJSON", "t", "w", "id", "iq", "iqref", "ud", "uq", "umax", "ufw"])
    cfg = json.loads(d["configJSON"])
    assert json.loads(d["caseJSON"]) == case
    q = case["q_v"]
    plateaus = {}
    for left_q, right_q, end in zip(q, q[1:], case["q_t"][1:]):
        key = abs(left_q)
        if left_q == right_q and key in (0, 100, 125) and key not in plateaus:
            plateaus[key] = observe(d, cfg, end)
    p0, p100, p125 = (plateaus[i] for i in (0, 100, 125))
    assert all(abs(p["speed_rad_s"] - 450) < .01 for p in plateaus.values())
    assert max(p0["max_tracking_error_A"], p100["max_tracking_error_A"]) < 2
    a, b = line_through(p0, p100, "q_measured_A")
    ar, br = line_through(p0, p100, "q_ref_A")
    predicted = interval(a, b, p0["Umax_V"])
    proj_pred125 = a * p125["q_measured_A"] + b

    # The true plant is used only from this point onward, to validate the predictor.
    e_psi, e_ld, e_lq, e_rs = case["errors"]
    psi = cfg["Psi"] * (1 + e_psi)
    ld = cfg["Ld"] * (1 + e_ld)
    lq = cfg["Lq"] * (1 + e_lq)
    rs = cfg["Rs"] * (1 + e_rs)
    omega = cfg["PolePairs"] * p0["speed_rad_s"]
    h = np.hypot(omega * ld, rs)
    a_true = (rs**2 + omega**2 * ld * lq) / h
    b_true = rs * omega * psi / h
    exact = interval(a_true, b_true, p0["Umax_V"])
    for point in plateaus.values():
        point["command_projection_minus_static_plant_V"] = (
            point["projection_V"] - (a_true * point["q_measured_A"] + b_true))
    return dict(case=case["id"], calibration_abs_current_A=[0, 100], validation_abs_current_A=125,
                sampled_holds=plateaus, slope_V_per_A=a, offset_V=b,
                oracle_slope_V_per_A=float(a_true), oracle_offset_V=float(b_true),
                estimated_current_range_A=predicted, oracle_current_range_A=exact,
                error_low_high_A=[actual - ideal for actual, ideal in zip(predicted, exact)],
                estimated_range_using_current_setpoints_A=interval(ar, br, p0["Umax_V"]),
                estimated_range_at_Ufw_A=interval(a, b, p0["Ufw_V"]),
                validation_projection_error_V=proj_pred125 - p125["projection_V"],
                validation_current_error_A=(p125["projection_V"] - b)/a - p125["q_measured_A"])


def bilateral_check(positive, negative):
    # An additional bench comparison needs three healthy plateaus at the same speed.
    # The opposing observations set the slope; the zero-current hold sets the offset.
    p0 = positive["sampled_holds"][0]
    p100 = positive["sampled_holds"][100]
    m100 = negative["sampled_holds"][100]
    a, offset_from_opposing = line_through(m100, p100, "q_measured_A")
    b = p0["projection_V"] - a*p0["q_measured_A"]
    return dict(slope_V_per_A=a, offset_from_zero_V=b,
                offset_from_opposing_100A_holds_V=offset_from_opposing,
                estimated_current_range_A=interval(a, b, p0["Umax_V"]))


if __name__ == "__main__":
    cases = json.loads((HERE / "manifest.json").read_text())
    calibration_ids = {f"q_{sign}_{machine}" for sign in ("pos", "neg")
                       for machine in ("nom", "lqp20")}
    rows = [analyse(case) for case in cases if case["id"] in calibration_ids]
    assert len(rows) == len(calibration_ids)
    by_case = {row["case"]: row for row in rows}
    combined = {machine: bilateral_check(by_case["q_pos_" + machine], by_case["q_neg_" + machine])
                for machine in ("nom", "lqp20")}
    output = dict(window_s=WINDOW, source_voltage="command dq before the modulator",
                  current_interval="projection of voltage disk; compare with current circle separately",
                  cases=rows, three_plateau_comparison=combined)
    print(json.dumps(output, indent=2, allow_nan=False))
    (HERE / "secant.json").write_text(json.dumps(output, indent=2, allow_nan=False) + "\n")
