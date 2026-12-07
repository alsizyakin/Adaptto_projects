"""Replay F07's q-current limiter and measure its loss of voltage headroom at 450 rad/s."""
import json
from pathlib import Path

import numpy as np
from scipy.io import loadmat

ROOT = Path(__file__).resolve().parents[4]
CASES = [
    ("f07_gain_ff_trial", "T3_w450_F07_cc_440_lqp20__k15000_f050"),
    ("f07_gain_ff_trial", "T3_w450_F07_cc_440_nom__k15000_f050"),
    ("qs_validation_20261119", "T3_w450_F07_ce_440_lqp20"),
]
FIELDS = "configJSON caseJSON t w ufw lq idref iqref qext id iq bq ud uq torque enorm ffApplied".split()


def replay(folder, name):
    data = loadmat(ROOT / "tmp" / folder / "results" / (name + ".mat"),
                   variable_names=FIELDS, simplify_cells=True)
    cfg = json.loads(data.pop("configJSON"))
    case = json.loads(data.pop("caseJSON"))
    data = {key: np.asarray(val, dtype=float) for key, val in data.items() if not key.startswith("_")}
    t = data["t"]
    omega_abs = np.maximum(np.abs(cfg["PolePairs"] * data["w"]), .1)
    iq_voltage = np.clip(data["ufw"] / (omega_abs * data["lq"]), 0, cfg["Is_max"])
    iq_circle = np.sqrt(np.maximum(0, cfg["Is_max"]**2 - data["idref"]**2))
    bound = np.minimum(iq_circle, iq_voltage)
    residual = np.clip(data["qext"], -bound, bound) - data["iqref"]
    peak_error = np.max(np.abs(residual))
    print(f"{name} ({len(t)} samples), maximum q reference reconstruction error {peak_error:.8g} A")
    assert peak_error < 5e-5, "Recorded final q reference differs from the implemented limit"

    # Each entry is a 50 ms terminal segment of the corresponding constant request.
    print("hold_end_s q_ext_A q_V_A q_circle_A d_ref_A q_ref_A d_A q_A torque_Nm")
    for k, (start, end) in enumerate(zip(case["q_t"], case["q_t"][1:])):
        q0, q1 = case["q_v"][k:k+2]
        if q0 != q1 or end < .5 or end-start < .05:
            continue
        mask = (t >= end-.05) & (t < end)
        values = [iq_voltage, iq_circle, *(data[n] for n in ("idref", "iqref", "id", "iq", "torque"))]
        print(f"{end:.6f} {q0:7.2f}", *(f"{np.mean(value[mask]):9.3f}" for value in values))

    if name != CASES[0][1]:
        return
    # After capture the q budget remains at the numerical floor through the end.
    at_floor = data["bq"] < .1
    last_free = np.flatnonzero(~at_floor)[-1]
    print(f"continuous q-budget collapse begins at {t[last_free+1]:.5f} s")
    # Constant q request, flux command inside its bounds, well after capture.
    i, j = np.searchsorted(t, [.91-1e-10, .95-1e-10])
    dt = t[j] - t[i]
    def slope(key):
        return (data[key][j] - data[key][i]) / dt
    trim_rate = cfg["Kpsi"] / cfg["Ld"] * np.mean(data["enorm"][i:j])
    ff_rate = slope("ffApplied") / cfg["Ld"]
    actual = slope("idref")
    print(f"d-reference slope in {t[i]:.3f}..{t[j]:.3f} s: integral {trim_rate:.1f}, "
          f"FF {ff_rate:+.1f}, total estimate {trim_rate + ff_rate:.1f}, measured {actual:.1f} A/s")
    assert abs(actual - (trim_rate + ff_rate)) < 2


if __name__ == "__main__":
    for scenario in CASES:
        replay(*scenario)
