"""Prepare static stairs and two unloading profiles using the pinned F07 snapshot.

From the project root run this script, then e.g.
matlab -batch "addpath('tmp/q_static_resource'); run_q_static('F07','^q_pos_lqp20$','pos_lqp20')"
Other lanes are pos_nom, neg_nom, neg_lqp20, drop_pos_lqp20 and drop_neg_lqp20.
The follow-up prediction test has its own manifest. Use the following MATLAB
call after adding tmp/q_static_resource to the path, from the project root:
run_q_static('F07','^q_prevent_neg_lqp20$','prevent_neg', ...
    fullfile(pwd,'docs/data/control_fixes/q_static_resource/prevent_manifest.json'))
To reproduce the independent repeat used in verify.py:
run_q_static('F07','^q_repeat_neg_nom$','repeat_neg', ...
    fullfile(pwd,'tmp/q_static_resource/repeat_manifest.json'))
"""
import hashlib
import json
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
WORK = ROOT / "tmp/q_static_resource"
SOURCE = "ideal_source_drive_Idff_aug_param_F07qs_test.slx"
SHA = "343bc7daf00c13558cf7a5717d5bfb6a552fff7d4e643c8d983702baed0a7386"


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Unexpected harness revision at {old!r}")
    return source.replace(old, new)


def main():
    dest = WORK / "sources" / SOURCE
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        if hashlib.sha256((ROOT / SOURCE).read_bytes()).hexdigest() != SHA:
            raise ValueError("The saved F07 has changed; supply the specified snapshot.")
        shutil.copyfile(ROOT / SOURCE, dest)
    assert hashlib.sha256(dest.read_bytes()).hexdigest() == SHA
    script = (HERE.parent / "qs_validation_20261119/run_validation.m").read_text()
    script = replace_once(script, "function run_validation(", "function run_q_static(")
    script = replace_once(script, "fileparts(fileparts(fileparts(fileparts(fileparts(mfilename('fullpath'))))))",
                          "fileparts(fileparts(fileparts(mfilename('fullpath'))))")
    script = replace_once(script, "work=fullfile(root,'tmp','qs_validation_20261119')",
                          "work=fullfile(root,'tmp','q_static_resource')")
    script = replace_once(script, "4dd7b5fe416ae3b2e6676265e5e3beeb26b8bdc8241940920cce4a729d5c90bd", SHA)
    script = replace_once(script, "extra={};",
                          r"extra={sprintf('Low-Pass Filter\n(Discrete or Continuous)2'),1,'qfiltered'};")
    anchor = "if strcmp(version,'F06'), cfg.switch4"
    script = replace_once(script, anchor, """cfg.gain18=ws.evalin(get_param([model '/Gain18'],'Gain'));
cfg.ffSwitch=get_param([model '/Manual Switch1'],'CurrentSetting');
cfg.qFilterT=ws.evalin(get_param([model '/' sprintf('Low-Pass Filter\\n(Discrete or Continuous)2')],'T'));
assert(cfg.Kpsi==15000 && cfg.gain18==0 && strcmp(cfg.ffSwitch,'1') && cfg.qFilterT==0.05);
""" + anchor)
    (WORK / "run_q_static.m").write_text(script)
    cases = []
    for name, sign in (("pos", 1), ("neg", -1)):
        q_t = [0, .95]
        q_v = [0, 0]
        for magnitude in (100, 125, 135, 145, 160, 0):
            q_t.extend([round(q_t[-1]+.01, 3), round(q_t[-1]+.41, 3)])
            q_v.extend([sign*magnitude]*2)
        for fault, offset in (("nom", 0), ("lqp20", .2)):
            cases.append(dict(model="F07", id=f"q_{name}_{fault}", reference=f"q_{name}_nom",
                              saved=False, vdc=440, estimates=[0,0], errors=[0,0,offset,0],
                              speed_t=[0,.1,.55,q_t[-1]], speed_v=[0,0,450,450],
                              q_t=q_t, q_v=q_v, stop=q_t[-1]))
        # Independent test of unloading on the perturbed machine while the
        # external demand retains the same sign, before removing torque.
        q_t = [0,.95,.96,1.41,1.42,1.87,1.88,2.33]
        lowered = 132 if sign == 1 else 139
        q_v = [0,0,sign*160,sign*160,sign*lowered,sign*lowered,0,0]
        cases.append(dict(model="F07", id=f"q_drop_{name}_lqp20", reference="",
                          saved=False, vdc=440, estimates=[0,0], errors=[0,0,.2,0],
                          speed_t=[0,.1,.55,q_t[-1]], speed_v=[0,0,450,450],
                          q_t=q_t, q_v=q_v, stop=q_t[-1]))
    manifest = json.dumps(cases, indent=1)+"\n"
    (WORK/"manifest.json").write_text(manifest)
    (HERE/"manifest.json").write_text(manifest)
    nominal = next(case for case in cases if case["id"] == "q_neg_nom")
    repeat = dict(nominal, id="q_repeat_neg_nom")
    (WORK/"repeat_manifest.json").write_text(json.dumps([repeat], indent=1)+"\n")


if __name__ == "__main__":
    main()
