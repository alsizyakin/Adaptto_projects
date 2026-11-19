"""Prepare matched F07 gain/feedforward comparisons from the validated speed and torque profiles."""
import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
ARCHIVE = HERE.parent / "qs_validation_20261119" / "manifest.json"
WORK = ROOT / "tmp/f07_gain_ff_trial"
SCREEN = ((15000, 0), (20000, 0), (40000, 0), (10000, .5), (10000, 1),
          (20000, .5), (20000, 1))
CONFIRM = (
    "T3_acc_neg:ee:saved:15000:0", "T3_w450:ee:ich_high:15000:0",
    "T2_fast:cc:nom:15000:0", "T3_w450:cc:lqp20:15000:0",
    "T3_w450:cc:lqp20:15000:.5", "T3_w450:cc:ich_high:15000:.5",
    "T3_acc_neg:cc:nom:15000:.5", "T0_saved:ee:saved:15000:0",
    "T2_fast:cc:nom:15000:.5",
    "T3_acc_neg:ee:saved:20000:0", "T3_acc_neg:ee:saved:15000:.5",
    "T3_acc_neg:ee:saved:10000:1", "T3_acc_neg:ee:saved:20000:1",
    "T0_saved:ee:saved:15000:.5", "T3_w450:ee:ich_high:15000:.5",
)


def suffix(gain, weight):
    return f"__k{gain:d}_f{round(100*weight):03d}"


def prepare(extra):
    old = {row["id"]: row for row in json.loads(ARCHIVE.read_text())}
    experiments = {}

    def add(profile, mode, fault, gain, weight):
        for machine in dict.fromkeys(("nom", fault)):
            source = old[f"{profile}_F07_{mode}_440_{machine}"]
            spec = dict(source)
            tag = suffix(gain, weight)
            spec.update(id=source["id"] + tag, baseId=source["id"],
                        reference=source["reference"] + tag, Kpsi=gain, ffGain=float(weight))
            experiments[spec["id"]] = spec

    add("T3_acc_neg", "cc", "nom", 10000, 0.)
    for gain, weight in SCREEN:
        add("T3_acc_neg", "cc", "nom", gain, weight)
        add("T3_w450", "cc", "ich_high", gain, weight)
    for item in sorted(set(CONFIRM).union(extra)):
        profile, mode, fault, gain, weight = item.split(":")
        add(profile, mode, fault, int(gain), float(weight))
    return list(experiments.values())


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extra",action="append",default=[],metavar="PROFILE:MODE:FAULT:GAIN:WEIGHT")
    args=parser.parse_args()
    out=prepare(args.extra)
    WORK.mkdir(exist_ok=True,parents=True)
    text=json.dumps(out,indent=1)+"\n"
    for path in (HERE/"manifest.json",WORK/"manifest.json"):
        tmp=path.with_suffix(".new")
        tmp.write_text(text)
        tmp.replace(path)
    print(len(out),"experiments")
