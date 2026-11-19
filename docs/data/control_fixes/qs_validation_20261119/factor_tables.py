"""Summarize actual physical peaks and durations across shared C/C and estimator comparisons."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[3] / "tmp/qs_validation_20261119"
FACTORS = {
    "nom":"Номинал", "saved":"Сохранённый объект", "psim20":"Ψ −20%", "psip20":"Ψ +20%",
    "ldm20":"Ld −20%", "ldp20":"Ld +20%", "lqm20":"Lq −20%", "lqp20":"Lq +20%",
    "rsm20":"Rs −20%", "rsp20":"Rs +20%", "ich_low":"Ψ −20%, Ld +20%", "ich_high":"Ψ +20%, Ld −20%",
}
SCENARIOS = ("T3_acc_neg","T3_w450")
MODELS = ("F06","F07")


def num(n,d=1):
    return f"{n:.{d}f}".replace(".",",")


def measures(metric):
    obs = metric["observations"]
    duration = max(obs[k]["longest"][2] if obs[k]["longest"] else 0. for k in ("track_d","track_q"))
    return f"{num(metric['peak_I_A'])} / {num(duration*1000,2)}"


def main():
    metrics = json.loads((HERE / "metrics.json").read_text())
    manifest = json.loads((WORK / "manifest.json").read_text())
    by_id = {x["id"]:x for x in manifest}
    lines = ["# Парные испытания ошибок параметров и оценщиков","",
             "В каждой ячейке приведены физический пик полного тока за прогон, А, и наибольшая длительность непрерывной ошибки любой отдельной оси свыше 100 А после первых 50 мс, мс. Значение 0,00 во второй позиции допускает меньшую ошибку слежения и отклонение команды напряжения. Для каждой строки с отклонениями эталон имеет такие же скорость, запрос, шину и выбор оценок.","",
             "## Обе константы, 440 В","",
             "| Объект | F06, генераторный разгон | F07, генераторный разгон | F06, полка 450 | F07, полка 450 |",
             "|---|---:|---:|---:|---:|"]
    relevant = []
    for fault, label in FACTORS.items():
        ids = [f"{p}_{m}_cc_440_{fault}" for p in SCENARIOS for m in MODELS]
        row = [measures(metrics[i]) if i in metrics else "…" for i in ids]
        relevant.extend(ids)
        lines.append("| "+" | ".join([label]+row)+" |")
    lines.extend(["","## Раздельный выбор оценок","",
                  "Каждая конфигурация сопоставляется со своим эталоном. Приведены профили и отклонения, для которых запланированы все четыре положения.","",
                  "| Модель, профиль, объект | C/C | E/C (оценка Ψ) | C/E (оценка Lq) | E/E |",
                  "|---|---:|---:|---:|---:|"])
    entries = sorted({(r["model"],r["profile"],r["fault"]) for r in manifest if r['mode']=='ec'})
    for m,p,f in entries:
        ids = [f"{p}_{m}_{v}_440_{f}" for v in ("cc","ec","ce","ee")]
        relevant.extend(ids)
        row = [measures(metrics[i]) if i in metrics else "…" for i in ids]
        lines.append("| "+" | ".join([f"{m}, {p}, {FACTORS[f]}"]+row)+" |")
    assert all(i in by_id for i in relevant)
    lines += ["","[Интервалы и осциллограммы по случаям](events.md) · [Метрики по всем прогонам](metrics.json)"]
    (HERE/"factors.md").write_text("\n".join(lines)+"\n")
    print(f"{len(set(relevant) & metrics.keys())}/{len(set(relevant))} cases tabulated")


if __name__ == "__main__":
    main()
