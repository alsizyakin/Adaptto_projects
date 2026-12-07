"""Compare a pre-limited negative request with the original stair on nominal and Lq+20% motors."""
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.io import loadmat

from analyse import HERE, ROOT, RESULTS, measure


def main():
    specs = {c["id"]:c for c in json.loads((HERE / "manifest.json").read_text())}
    prevent = {}
    for path in sorted(HERE.glob("prevent*_manifest.json")):
        prevent.update({c["id"]:c for c in json.loads(path.read_text())})
    cases = [specs["q_neg_nom"], specs["q_neg_lqp20"], *prevent.values()]
    if len(cases) < 3:
        raise ValueError("Missing pre-limited scenario")
    figure, axes = plt.subplots(3, 2, figsize=(13.0, 7.7), sharex="col", sharey="row")
    figure.subplots_adjust(left=.09, right=.985, top=.81, bottom=.08, hspace=.14, wspace=.10)
    colors = ["#737a80", "#ac4a32", "#1c7087", "#725396"]
    rows = []
    labels = []
    handles = []
    native = ("t", "qext", "iqref", "iq", "idref", "id", "torque")
    if len(cases) > len(colors):
        raise ValueError("Configure a distinct color for each compared scenario")
    for case, col in zip(cases, colors):
        run = loadmat(RESULTS / (case["id"] + ".mat"), simplify_cells=True, variable_names=native)
        rows.extend(measure(case))
        name = case["id"]
        if name in prevent:
            limit = abs(min(case["q_v"]))
            label = f"Lq +20%, внешний предел {limit:.2f} А".replace(".",",")
        elif name=="q_neg_nom":
            label = "Номинал, исходная лестница"
        else:
            label = "Lq +20%, исходная лестница"
        labels.append(label)
        for j, (a,b) in enumerate(((2.1,2.7),(2.93,3.41))):
            m = (run["t"]>=a)&(run["t"]<=b)
            t = run["t"][m]
            ref = run["iqref"][m]
            handle, = axes[0,j].plot(t,run["iq"][m],color=col,lw=2.1)
            axes[0,j].plot(t,ref,color=col,lw=1.1,ls="--",alpha=.85)
            axes[1,j].plot(t,(run["idref"]-run["id"])[m],color=col,lw=1.45)
            axes[2,j].plot(t,run["torque"][m],color=col,lw=1.45)
            if j==0:
                handles.append(handle)
            axes[-1,j].set_xlim(a,b)
    figure.suptitle("Проверка предела при движении к отрицательной вершине",fontsize=16,y=.984)
    figure.legend(handles, labels, loc="upper center", ncol=min(len(labels),3), bbox_to_anchor=(.5,.94),
                  frameon=False,fontsize=9)
    axes[0,0].set_title("Увеличение отрицательного запроса")
    axes[0,1].set_title("Возврат внешнего запроса к нулю")
    axes[0,0].set_ylabel("Ток q, А\nпунктир — задание")
    axes[1,0].set_ylabel("Ошибка $i_d^*-i_d$, А")
    axes[2,0].set_ylabel("Момент, Н·м")
    for ax in axes.flat:
        ax.axhline(0,color="#a3abb1",lw=.8,alpha=.65)
        ax.grid(axis="y",alpha=.23)
    for ax in axes[-1]:
        ax.set_xlabel("Время, с")
    img = ROOT / "docs/img/control_fixes/q_static_resource/prevention.png"
    img.parent.mkdir(exist_ok=True,parents=True)
    figure.savefig(img,dpi=145)
    plt.close(figure)
    (HERE / "prevent_plateaus.json").write_text(json.dumps({"cases":[c["id"] for c in cases],"holds":rows},
                                                         indent=2,allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
