"""Check the actual dq voltage command and the matched input profiles in the saved runs."""
import json
from pathlib import Path

import numpy as np
from scipy.io import loadmat

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[3] / "tmp/qs_validation_20261119"


def longest(t, mask):
    boundaries = np.flatnonzero(np.diff(np.r_[False, mask, False]))
    if not len(boundaries):
        return 0.
    ends = np.minimum(boundaries[1::2], len(t)-1)
    return float((t[ends] - t[boundaries[::2]]).max())


def check(case):
    path = WORK / "results" / (case["id"] + ".mat")
    if not path.exists():
        return
    keys = ["t", "w", "qext", "ud", "uq", "bq", "rawq", "limitedq",
            "qcomp", "ufw", "selected", "id", "iq", "idref", "iqref", "wcmd", "vdc",
            "nativePeakUTerm", "configJSON", "caseJSON"]
    raw = loadmat(path, variable_names=keys, simplify_cells=True)
    record = json.loads(raw["caseJSON"])
    for key in ("id", "model", "errors", "estimates", "vdc", "stop"):
        assert record[key] == case[key], (case["id"], key, record[key], case[key])
    t, w, q = (raw[k].astype(float) for k in ("t", "w", "qext"))
    speed_error = np.abs(w - np.interp(t, case["speed_t"], case["speed_v"]))
    q_error = np.abs(q - np.interp(t, case["q_t"], case["q_v"]))
    u = np.hypot(raw["ud"].astype(float), raw["uq"].astype(float))
    limit = case["vdc"] * .98 / np.sqrt(3.)
    i = np.argmax(u)
    result = {"w_error_max":float(max(speed_error)), "qext_error_max":float(max(q_error)),
              "u_limit_V":float(limit), "u_peak_V":float(u[i]), "u_peak_t":float(t[i]),
              "above_budget_1V_longest_s":longest(t, u > limit+1.),
              "above_budget_1V_total_s":float(np.sum(np.diff(t)*(u[:-1]>limit+1.))),
              "above_budget_1V_after_start_longest_s":longest(t, (u>limit+1.)&(t>=.05)),
              "q_outside_band_V":float(np.max(np.abs(raw["uq"])-raw["bq"])),
              "at_u_peak":{k:float(raw[k][i]) for k in ("w", "qext", "idref", "id", "iqref", "iq", "uq", "ud", "bq")}}
    for key in ("rawq", "limitedq"):
        if key in raw and "qcomp" in raw:
            result["uq_minus_"+key+"_plus_comp_max_abs_V"] = float(np.max(np.abs(
                raw["uq"].astype(float) - raw[key].astype(float) - raw["qcomp"].astype(float))))
    if "selected" in raw:
        result["switch4_plus_uq_max_abs_V"] = float(np.max(np.abs(raw["selected"]+raw["uq"])))
    if "ufw" in raw:
        result["measured_ufw_range_V"] = [float(np.min(raw["ufw"])),float(np.max(raw["ufw"]))]
    if "nativePeakUTerm" in raw:
        result["terminal_measured_peak_V"] = float(raw["nativePeakUTerm"])
    if "vdc" in raw:
        result["measured_dc_max_error_V"] = float(np.max(np.abs(raw["vdc"]-case["vdc"])))
    if "wcmd" in raw:
        result["speed_source_max_error_rad_s"] = float(np.max(np.abs(raw["wcmd"]-np.interp(t,case["speed_t"],case["speed_v"]))))
    assert result["qext_error_max"] < .2
    assert result.get("speed_source_max_error_rad_s",0.) < .1
    assert result.get("measured_dc_max_error_V",0.) < .1
    return result


def main():
    rows = json.loads((WORK / "manifest.json").read_text())
    stats = {row["id"]: val for row in rows if (val := check(row)) is not None}
    (HERE / "voltage_checks.json").write_text(json.dumps(stats, indent=1, allow_nan=False)+"\n")
    print(f"Checked {len(stats)} of {len(rows)} cases.")


if __name__ == "__main__":
    main()
