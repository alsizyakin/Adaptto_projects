"""График из сохранённой вырезки. Ключ --refresh заново извлекает точные выборки MAT."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
WINDOW = (1.153, 1.159)
CASES = ("F06", "F07")
CLIP = HERE / "detail_onset.npz"
FIGURE = ROOT / "docs/img/control_fixes/qs_review_20261118/detail_onset.png"


def extract():
    from scipy.io import loadmat

    arrays = {}
    for case in CASES:
        folder = ROOT / "tmp/qs_review_20261118" / case
        data = loadmat(folder / "raw_work.mat", simplify_cells=True)["data"]
        cfg = json.loads((folder / "config.json").read_text())
        t = data["ref"]["t"]
        pick = (t >= WINDOW[0]) & (t <= WINDOW[1])
        subset = {"t": t[pick], "idreq": data["ref"]["y"][pick, 0],
                  "iqreq": data["ref"]["y"][pick, 1], "imax": cfg["Is_max"],
                  "umax": cfg["VDC"] * cfg["mMaxCurrent"] / np.sqrt(3)}
        for signal in ("id", "iq", "ud", "uq"):
            assert np.array_equal(t, data[signal]["t"])
            subset[signal] = data[signal]["y"][pick]
        ta = data["abc"]["t"]
        pa = (ta >= WINDOW[0]) & (ta <= WINDOW[1])
        subset["ta"] = ta[pa]
        subset["iabc"] = data["abc"]["y"][pa]
        arrays.update({f"{case}_{key}": value for key, value in subset.items()})
    np.savez_compressed(CLIP, **arrays)


def draw(data):
    fig, axes = plt.subplots(4, 2, figsize=(12, 8.6), sharex=True, sharey="row")
    fig.subplots_adjust(top=.855, bottom=.075, left=.09, right=.975, hspace=.22, wspace=.10)
    fig.suptitle("ОП при отрицательном задании Iq · окно 1,153–1,159 с", y=.978,
                 fontsize=17, fontweight="bold")
    fig.text(.5, .931, "E/E в обеих моделях. Токи и напряжения регулятора — каждые 10 мкс, "
             "|I| — по трём фазам на сетке решателя.", ha="center", fontsize=10)
    fig.text(.5, .903, "Вертикальные метки F06 показывают достижение предела |U| (1,15435 с) "
             "и выбор всего напряжения по d (1,15705 с).", ha="center", fontsize=10)

    for col, case in enumerate(CASES):
        s = {key.removeprefix(case + "_"): data[key] for key in data.files
             if key.startswith(case + "_")}
        t = (s["t"] - WINDOW[0]) * 1000
        ta = (s["ta"] - WINDOW[0]) * 1000
        current = np.sqrt(np.square(s["iabc"]).sum(axis=1) * (2 / 3))
        ax = axes[:, col]
        ax[0].set_title(case, fontsize=12, fontweight="bold", pad=5)
        for row, signal in enumerate(("iq", "id")):
            ax[row].step(t, s[signal], where="post", color="#184d76", lw=2, label="Измерение")
            ax[row].step(t, s[signal + "req"], where="post", color="#d1710b", lw=1.7,
                         ls=(0, (4, 3)), label="Конечное задание")
        ax[2].step(t, s["ud"], where="post", color="#184d76", label="Ud", lw=1.9)
        ax[2].step(t, s["uq"], where="post", color="#00846c", label="Uq", lw=1.9)
        ax[2].step(t, np.hypot(s["ud"], s["uq"]), where="post", color="#975486",
                   ls="--", lw=1.5, label="|U|")
        ax[3].plot(ta, current, color="#184d76", lw=1.7)
        ax[3].axhline(s["imax"], ls="--", lw=1.1, color="#676767")
        ax[3].set_xlabel("Время от 1,153 с, мс")
        for row, ylabel in enumerate(("Iq, А", "Id, А", "Напряжение, В", "|I|, А")):
            if col == 0:
                ax[row].set_ylabel(ylabel)
            ax[row].grid(color="#d7dce0", lw=.6)
            ax[row].set_xlim(0, 6)
        if case == "F06":
            # Подход к границе и достижение предела Ud различаются на несколько миллисекунд.
            at_circle = np.abs(np.hypot(s["ud"], s["uq"]) - s["umax"]) < 1e-5
            at_corner = (np.abs(s["ud"] - s["umax"]) < .01) & (np.abs(s["uq"]) < .1)
            events = [np.flatnonzero(mask)[0] for mask in (at_circle, at_corner)]
            assert np.allclose(s["t"][events], [1.15435, 1.15705], atol=1e-10, rtol=0)
            for a in ax:
                for index, style in zip(events, ("--", ":")):
                    a.axvline(t[index], color="#707070", ls=style, lw=1.1, zorder=0)
            k = np.argmax(current)
            ax[3].plot(ta[k], current[k], "o", color="#184d76", ms=4)
            ax[3].annotate(f"{current[k]:.1f} А".replace(".", ","), (ta[k], current[k]),
                           xytext=(-9, -9), textcoords="offset points", ha="right")
        else:
            ax[0].legend(loc="lower left", fontsize=9, frameon=False)
            ax[2].legend(loc="lower left", fontsize=9, frameon=False, ncol=3)
            ax[3].text(5.85, s["imax"] + 15, "420 А", ha="right", color="#545454")
    axes[2, 0].set_ylim(-12, 270)
    axes[3, 0].set_ylim(190, 850)
    fig.savefig(FIGURE, dpi=165)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true")
    if parser.parse_args().refresh:
        extract()
    with np.load(CLIP) as clip:
        draw(clip)
