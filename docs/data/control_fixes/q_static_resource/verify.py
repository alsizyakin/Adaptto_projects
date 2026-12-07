"""Verify the model copies, diagnostics and independent nominal repeat."""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from scipy.io import loadmat

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
WORK = ROOT / "tmp/q_static_resource"
sys.path.insert(0, str(HERE.parent / "qs_validation_20261119"))
from integrity import topology
from prepare import SHA, SOURCE


def main():
    original = WORK / "sources" / SOURCE
    assert hashlib.sha256(original.read_bytes()).hexdigest() == SHA
    assert hashlib.sha256((ROOT/SOURCE).read_bytes()).hexdigest() == SHA
    ref = topology(original)
    lanes = sorted(WORK.glob("runner_F07_*/drv_*.slx"))
    assert lanes and all(topology(p) == ref for p in lanes)
    rows = []
    for name in ("manifest.json", "prevent_manifest.json"):
        rows.extend(json.loads((HERE / name).read_text()))
    results = WORK / "results"
    signals = "t id iq idref iqref torque ud uq qcomp bq rawq limitedq uqreq wcmd qext qfiltered".split()
    residuals = {}
    for row in rows:
        d = loadmat(results / (row["id"] + ".mat"), simplify_cells=True,
                    variable_names=signals + ["caseJSON","configJSON"])
        assert json.loads(d["caseJSON"]) == row
        cfg = json.loads(d["configJSON"])
        assert cfg["sha"] == SHA and cfg["Kpsi"] == 15000 and cfg["ffSwitch"] == "1"
        assert cfg["gain18"] == 0 and cfg["qFilterT"] == .05
        assert all(np.isfinite(d[s]).all() and d[s].shape == d["t"].shape for s in signals)
        assert np.max(np.abs(np.diff(d["t"]) - 1e-5)) < 1e-9
        assert abs(d["t"][-1] - row["stop"]) < 1e-8
        residual = (d["uqreq"]-d["uq"]).astype(float) - (d["rawq"]-d["limitedq"]).astype(float)
        residuals[row["id"]] = float(np.max(np.abs(residual)))
    assert max(residuals.values()) < .002
    d = loadmat(results/"q_neg_nom.mat", variable_names=signals)
    r = loadmat(results/"q_repeat_neg_nom.mat", variable_names=signals)
    repeat = {s: float(np.max(np.abs(d[s]-r[s]))) for s in signals}
    assert max(repeat.values()) < 1e-4
    output = dict(model_sha256=SHA, topology=ref, copies=len(lanes),
                  primary_case_count=len(rows), max_residual_mismatch_V=residuals,
                  independent_repeat_max_difference=repeat)
    (HERE/"verification.json").write_text(json.dumps(output, indent=2)+"\n")
    print(f"{len(rows)} primary simulations; {len(lanes)} verified copies; repeat {max(repeat.values()):.3g}")


if __name__ == "__main__":
    main()
