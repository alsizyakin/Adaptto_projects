"""Verify the F07 trial against the original validation data and the SLX snapshots."""
import json
import sys
from pathlib import Path

import numpy as np
from scipy.io import loadmat

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
WORK = ROOT / "tmp/f07_gain_ff_trial"
ARCHIVE = ROOT / "tmp/qs_validation_20261119/results"
sys.path.insert(0, str(HERE.parent / "qs_validation_20261119"))
from integrity import EXPECTED, digest, topology


def verify():
    hashes = {}
    for model, expected in EXPECTED.items():
        model_file = ROOT / f"ideal_source_drive_Idff_aug_param_{model}qs_test.slx"
        hashes[model] = digest(model_file.read_bytes())
        assert hashes[model] == expected, model_file
    snapshot = WORK / "sources/ideal_source_drive_Idff_aug_param_F07qs_test.slx"
    assert digest(snapshot.read_bytes()) == hashes["F07"]
    ref = topology(snapshot)
    lanes = sorted(WORK.glob("runner_F07_*/drv_*.slx"))
    assert lanes and all(topology(path) == ref for path in lanes)

    cases = json.loads((HERE / "manifest.json").read_text())
    by_id = {case["id"]: case for case in cases}
    archived = {case["id"]: case for case in json.loads(
        (HERE.parent / "qs_validation_20261119/manifest.json").read_text())}
    compare = ["t", "wcmd", "qext", "w"]
    diagnostics = ["configJSON", "caseJSON", "ffResidual_Wb", "trimResidual_Wb", "integratorResidual_Wb",
                   "kApplied", "ffScale", "ffApplied", "dtFOC", "peakI"]
    verified = []
    for c in cases:
        old = archived[c["baseId"]]
        assert all(c[k] == v for k, v in old.items() if k not in ("id", "reference")), c["id"]
        nominal = by_id[c["reference"]]
        assert nominal["fault"] == "nom" and all(nominal[k] == c[k] for k in (
            "profile", "mode", "estimates", "speed_t", "speed_v", "q_t", "q_v", "vdc", "Kpsi", "ffGain"))
        path = WORK / "results" / (c["id"] + ".mat")
        base_path = ARCHIVE / (c["baseId"] + ".mat")
        d = loadmat(path, simplify_cells=True, variable_names=compare + diagnostics)
        b = loadmat(base_path, simplify_cells=True, variable_names=compare)
        assert json.loads(d["caseJSON"]) == c
        config = json.loads(d["configJSON"])
        assert config["sha"] == hashes["F07"] and d["dtFOC"] == 1e-5
        assert np.all(d["kApplied"] == c["Kpsi"]) and np.all(d["ffScale"] == c["ffGain"])
        assert all(np.array_equal(d[k], b[k]) for k in ("t", "qext", "wcmd")), c["id"]
        speed_diff = float(np.max(np.abs(d["w"] - b["w"])))
        assert speed_diff < .01 and d["integratorResidual_Wb"] < 2e-6, c["id"]
        assert d["ffResidual_Wb"] < 1e-6 and d["trimResidual_Wb"] < 1e-6
        applied = float(np.max(np.abs(d["ffApplied"])))
        assert (applied > 0) == (c["ffGain"] > 0)
        verified.append(dict(id=c["id"], speed_difference_rad_s=speed_diff, peak_applied_ff_Wb=applied,
                             integrator_residual_Wb=d["integratorResidual_Wb"]))
    base = next(c for c in cases if c["Kpsi"] == 10000 and c["ffGain"] == 0)
    signals = ["id", "iq", "idref", "iqref", "ud", "uq", "torque", "iphys", "peakI", "nPeakTime"]
    rerun = loadmat(WORK / "results" / (base["id"] + ".mat"), variable_names=signals)
    initial = loadmat(ARCHIVE / (base["baseId"] + ".mat"), variable_names=signals)
    repeat_diff = {k: float(np.max(np.abs(initial[k] - rerun[k]))) for k in signals}
    assert max(repeat_diff.values()) < .001, repeat_diff
    out = dict(source_hashes=hashes, topology=ref, verified_lanes=[p.stem for p in lanes],
               total=len(cases), baseline_repeat_max_difference=repeat_diff, cases=verified)
    (HERE / "verification.json").write_text(json.dumps(out, indent=2) + "\n")
    print(f"{len(cases)} cases, {len(lanes)} simulation copies, "
          f"maximum speed difference {max(row['speed_difference_rad_s'] for row in verified):.6f} rad/s")


if __name__ == "__main__":
    verify()
