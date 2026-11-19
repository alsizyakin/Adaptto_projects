"""Compare model topology and embedded chart code between snapshots and simulation lanes."""
import hashlib
import json
import zipfile
from pathlib import Path
from xml.etree import ElementTree as XML

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
WORK = ROOT / "tmp/qs_validation_20261119"
EXPECTED = {
    "F06": "cc23c30ecfebe39cb8e49b3f4cacf8a66234b87ca5df5c3860033870f2753d73",
    "F07": "4dd7b5fe416ae3b2e6676265e5e3beeb26b8bdc8241940920cce4a729d5c90bd",
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def topology(path):
    blocks, wires, code = [], [], []
    with zipfile.ZipFile(path) as z:
        for filename in sorted(z.namelist()):
            if filename.startswith("simulink/systems/system_") and filename.endswith(".xml"):
                system = XML.fromstring(z.read(filename))
                for b in system.findall("Block"):
                    blocks.append((filename, b.get("SID"), b.get("Name"), b.get("BlockType"),
                                   b.findtext("P[@Name='SourceBlock']") or ""))
                for line in system.findall("Line"):
                    source = line.findtext("P[@Name='Src']") or ""
                    targets = [p.text or "" for p in line.iter("P") if p.get("Name") == "Dst"]
                    wires.append((filename, source, sorted(targets)))
            if filename.startswith("simulink/stateflow/chart_") and filename.endswith(".xml"):
                root = XML.fromstring(z.read(filename))
                scripts = [p.text or "" for p in root.iter("P") if p.get("Name") == "script"]
                code.extend((filename, text) for text in scripts)
    obj = (sorted(blocks), sorted(wires), sorted(code))
    return {"blocks":len(blocks), "nets":len(wires), "embedded_scripts":len(code),
            "topology_and_code_sha256":digest(json.dumps(obj, ensure_ascii=False).encode())}


def main():
    report = {}
    for model, expected in EXPECTED.items():
        filename = f"ideal_source_drive_Idff_aug_param_{model}qs_test.slx"
        snap = WORK / "sources" / filename
        original = ROOT / filename
        assert digest(snap.read_bytes()) == expected
        ref = topology(snap)
        lanes = {}
        for path in sorted(WORK.glob(f"runner_{model}_*/drv_*.slx")):
            other = topology(path)
            lanes[path.parent.name] = other == ref
            assert other == ref, (path, ref, other)
        report[model] = dict(snapshot_sha256=expected, root_at_check_sha256=digest(original.read_bytes()),
                             **ref, lanes=lanes)
    (HERE/"integrity.json").write_text(json.dumps(report, indent=2)+"\n")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
