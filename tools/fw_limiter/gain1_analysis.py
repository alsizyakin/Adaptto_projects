#!/usr/bin/env python3
"""Compare the two Gain15=1 cases without running or modifying a simulation.

Run once the case files exist; an incomplete set is reported without polling.
python3 tools/fw_limiter/gain1_analysis.py --root tmp/gain15_one_20261117 \
    --out docs/img/control_fixes/gain15_one_20261117 \
    --data docs/data/control_fixes/gain15_one_20261117
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
import json
from pathlib import Path
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np
from scipy.io import loadmat

from qstest_analysis import (Case, native_value, voltage_limit_contract,
                            add_voltage_limit_curves)


ZOOM = (1.98, 2.16)
PHASE_TIMES = (0.1, 0.15, 0.2, 1.15, 1.5, 1.6, 2.0, 2.1, 2.2)


@dataclass
class Run:
    case: Case
    configuration: dict

    @property
    def label(self):
        return "FF включён, множитель 1" if self.case.spec["ffEnabled"] else "FF отключён"

    @property
    def color(self):
        return "#cf741c" if self.case.spec["ffEnabled"] else "#161616"


def add_derived_curves(run):
    """Only linear display transforms; no native metric is estimated from bins."""
    case = run.case
    p = case.summary["parameters"]
    psi = p["Psi"] * (1 + p["deltaPsi"])
    ld = p["Ld"] * (1 + p["deltaLd"])
    for source, target in (("Id_physical", "flux_d_signed"),
                           ("Idref", "flux_d_reference")):
        case.traces[target] = {
            stat: psi + ld * np.asarray(case.traces[source][stat], dtype=float)
            for stat in ("y", "mean", "min", "max")}
    gain = float(run.configuration["qVoltageGain"])
    case.traces["Iq_voltage_limit_after_gain15"] = {
        stat: gain * np.asarray(value, dtype=float)
        for stat, value in case.traces["Iq_voltLim"].items()}


def draw(ax, run, name, style="-", scale=1.0, band=True, window=None,
         width=1.35):
    case = run.case
    y = case.curve(name, "mean")
    if y is None:
        return
    mask = np.ones(case.t.size, dtype=bool)
    if window:
        mask = (case.t >= window[0]) & (case.t <= window[1])
    t = case.t[mask]
    ax.plot(t, y[mask]*scale, color=run.color, ls=style, lw=width)
    if band:
        lo, hi = case.curve(name, "min"), case.curve(name, "max")
        if lo is not None and hi is not None:
            ax.fill_between(t, lo[mask]*scale, hi[mask]*scale,
                            color=run.color, alpha=.13, linewidth=0)


def component_legend(ax, items, loc="best"):
    ax.legend([Line2D([], [], color=".42", ls=style, lw=1.2)
               for _, style in items], [label for label, _ in items],
              fontsize=8, loc=loc, framealpha=.88)


def base(ax, label, window):
    ax.set_ylabel(label)
    ax.grid(alpha=.25)
    ax.set_xlim(*window)
    for t in PHASE_TIMES:
        if window[0] < t < window[1]:
            ax.axvline(t, color=".65", alpha=.4, lw=.6)


def finish(fig, axes, runs, title, path, note=""):
    kpsi = {float(r.configuration["Kpsi"]) for r in runs}
    if len(kpsi) != 1:
        raise ValueError("The comparison has different trim integral gains")
    title = title.replace("Gain15 = 1:", f"Gain15 = 1, Kψ = {next(iter(kpsi)):g}:")
    fig.suptitle(title, y=.992, fontsize=15)
    fig.legend([Line2D([], [], color=r.color, lw=1.8) for r in runs],
               [r.label for r in runs], loc="upper center", ncol=2,
               bbox_to_anchor=(.5, .958), fontsize=10, frameon=False)
    for ax in axes[-1]:
        ax.set_xlabel("Время, с")
    footer = ("Линии: средние по бинам 0,25 мс; полоса: min–max исходных выборок. "
              "Численные метрики — по native summary.")
    if note:
        footer += "\n" + note
    fig.text(.5, .009, footer, ha="center", va="bottom", fontsize=8.5)
    fig.subplots_adjust(left=.075, right=.98, top=.90, bottom=.075,
                        hspace=.29, wspace=.23)
    fig.savefig(path, dpi=140)
    plt.close(fig)
    return path.name


def entry_zoom(runs, out):
    """Different native event windows in separate columns, not a shared timeline."""
    windows = {"gain1_saved": (1.535, 1.543), "gain1_other_ff": (1.583, 1.592)}
    colors = {"d": "#226fbb", "q": "#cf741c"}
    fig, axes = plt.subplots(3, 2, figsize=(16, 10), sharex="col")
    kpsi = float(runs[0].configuration["Kpsi"])
    fig.suptitle(f"Gain15 = 1, Kψ = {kpsi:g}: вход в длительное насыщение", y=.99, fontsize=15)
    for column, run in enumerate(runs):
        case, window = run.case, windows[run.case.id]
        mask = (case.t >= window[0]) & (case.t <= window[1])
        t = case.t[mask]

        def signal(ax, name, color, style="-", scale=1):
            y = case.curve(name, "mean")[mask]*scale
            ax.plot(t, y, color=color, ls=style, marker=".", ms=2.5, lw=1.2)
            lo, hi = case.curve(name, "min"), case.curve(name, "max")
            if lo is not None and hi is not None:
                ax.fill_between(t, lo[mask]*scale, hi[mask]*scale,
                                color=color, alpha=.13, linewidth=0)

        for axis in ("d", "q"):
            signal(axes[0, column], f"I{axis}_physical", colors[axis])
            signal(axes[0, column], f"I{axis}ref", colors[axis], "--")
            signal(axes[1, column], f"U{axis}", colors[axis])
            signal(axes[1, column], f"U{axis}_raw", colors[axis], "--")
        signal(axes[2, column], "psi_cmd", "#226fbb", scale=1000)
        signal(axes[2, column], "trim_state", "#226fbb", "--", scale=1000)
        error_ax = axes[2, column].twinx()
        signal(error_ax, "e_norm", "#8258a7")
        error_ax.set_ylabel("Нормированная ошибка U", color="#8258a7", fontsize=9)
        error_ax.tick_params(axis="y", colors="#8258a7", labelsize=8)
        starts = []
        for axis in ("d", "q"):
            intervals = np.asarray(case.summary["saturation"][axis+"_negative"]["intervals_ge_1ms"], dtype=float)
            if not intervals.size:
                continue
            for start, _, duration in intervals.reshape(-1, 3):
                if window[0] <= start <= window[1]:
                    starts.append(f"{axis}−: {start:.5f} с")
                    for ax in axes[:, column]:
                        ax.axvline(start, color=colors[axis], ls=":", lw=.8)
        axes[0, column].set_title(f"{run.label}\n{window[0]:.3f}–{window[1]:.3f} с; " + "; ".join(starts), fontsize=10)
        axes[0, column].legend([
            Line2D([], [], color=colors[axis], ls=style) for axis, style in
            (("d", "-"), ("d", "--"), ("q", "-"), ("q", "--"))],
            ["Id", "Idref", "Iq", "Iqref"], fontsize=8, ncol=2, loc="best")
        axes[1, column].legend([
            Line2D([], [], color=colors[axis], ls=style) for axis, style in
            (("d", "-"), ("d", "--"), ("q", "-"), ("q", "--"))],
            ["Ud limited", "Ud raw", "Uq limited", "Uq raw"], fontsize=8, ncol=2, loc="best")
        axes[2, column].legend([Line2D([], [], color="#226fbb"),
                               Line2D([], [], color="#226fbb", ls="--"),
                               Line2D([], [], color="#8258a7")],
                              ["ψcmd", "Состояние trim", "e_norm (правая шкала)"],
                              fontsize=8, loc="best")
        for ax, label in zip(axes[:, column], ("Токи d/q, А", "Напряжения d/q, В", "Команда ослабления, мВб")):
            base(ax, label, window)
        axes[-1, column].set_xlabel("Время, с — отдельная шкала для каждого режима")
    fig.text(.5, .013, "Точки/линии — средние по бинам 0,25 мс, полоса — min–max. Частоты колебаний по этим данным не оценены.\n"
             "Вертикали и времена в заголовках — начала отрицательного PI-насыщения из native-интервалов ≥1 мс, попавшие в выбранное окно.",
             ha="center", va="bottom", fontsize=8.5)
    fig.subplots_adjust(left=.075, right=.94, top=.87, bottom=.09, hspace=.30, wspace=.31)
    path = out / "04_entry_zoom.png"
    fig.savefig(path, dpi=140)
    plt.close(fig)
    return path.name


def overview(runs, out):
    end = max(r.case.t[-1] for r in runs)
    window = (0, float(end))
    fig, axes = plt.subplots(4, 2, figsize=(16, 13), sharex=True)
    a = axes.ravel()
    for r in runs:
        draw(a[0], r, "speed")
        draw(a[1], r, "Iabs_physical", band=True)
        draw(a[1], r, "Iref_abs", "--")
        draw(a[2], r, "Id_physical", band=True)
        draw(a[2], r, "Idref", "--")
        draw(a[3], r, "Iq_physical", band=True)
        draw(a[3], r, "Iqref", "--")
        draw(a[4], r, "P_mech", scale=.001, band=True)
        draw(a[5], r, "flux_d_signed", scale=1000, band=True)
        draw(a[5], r, "flux_d_reference", "--", scale=1000)
        draw(a[6], r, "FF_applied", ":", scale=1000)
        draw(a[6], r, "trim_state", "--", scale=1000)
        draw(a[6], r, "psi_cmd", scale=1000)
        draw(a[7], r, "e_norm", band=True)
    limit = runs[0].case.summary["parameters"]["Is_max"]
    a[1].axhline(limit, color="#a33232", ls=":", lw=1)
    a[1].text(.99, .96, f"Is,max = {limit:g} А", ha="right", va="top",
              transform=a[1].transAxes, fontsize=8, color="#a33232")
    a[5].axhline(0, color=".5", lw=.8)
    a[7].axhline(0, color=".5", lw=.8)
    for i in (1, 2, 3):
        component_legend(a[i], [("Фактический ток", "-"), ("Окончательное задание", "--")])
    component_legend(a[5], [("Ψ + Ld·Id", "-"), ("Ψ + Ld·Idref", "--")])
    component_legend(a[6], [("ψcmd", "-"), ("Состояние trim", "--"), ("FF применённый", ":")])
    hold_window = (1.30, 1.35)
    detail = a[2].inset_axes([.44, .49, .53, .37])
    for run in runs:
        draw(detail, run, "Id_physical", window=hold_window, width=.9)
        draw(detail, run, "Idref", "--", window=hold_window, width=.9)
    detail.set_xlim(*hold_window)
    detail.set_title("Id/Idref на полке 240 рад/с, 1,30–1,35 с", fontsize=8,
                     bbox={"facecolor": "white", "edgecolor": "none", "pad": 1})
    detail.tick_params(labelsize=7)
    detail.grid(alpha=.2)
    labels = ["ωm, рад/с", "Модуль тока, А", "Id, А", "Iq, А", "Pмех, кВт",
              "Знаковый d-поток, мВб", "Команда ослабления, мВб", "Нормированная ошибка U"]
    for ax, label in zip(a, labels):
        base(ax, label, window)
    return finish(fig, axes, runs, "Gain15 = 1: общий обзор двух режимов FF",
                  out / "01_overview.png", "Ψ + Ld·Id вычислен с фактическими параметрами машины; знак сохранён.")


def decel_tracking(runs, out):
    fig, axes = plt.subplots(4, 2, figsize=(16, 13), sharex=True)
    a = axes.ravel()
    for r in runs:
        for index, actual, requested in ((0, "Id_physical", "Idref"),
                                         (1, "Iq_physical", "Iqref"),
                                         (2, "Iabs_physical", "Iref_abs")):
            draw(a[index], r, actual, band=True, window=ZOOM)
            draw(a[index], r, requested, "--", window=ZOOM)
        draw(a[3], r, "flux_d_signed", scale=1000, band=True, window=ZOOM)
        draw(a[3], r, "flux_d_reference", "--", scale=1000, window=ZOOM)
        draw(a[4], r, "Ud", band=True, window=ZOOM)
        draw(a[4], r, "Ud_raw", "--", band=True, window=ZOOM)
        draw(a[5], r, "Uq", band=True, window=ZOOM)
        draw(a[5], r, "Uq_raw", "--", band=True, window=ZOOM)
        draw(a[5], r, "Uq_limit", ":", window=ZOOM, width=1)
        draw(a[5], r, "Uq_limit", ":", scale=-1, window=ZOOM, width=1)
        draw(a[6], r, "integrator_d", band=True, window=ZOOM)
        draw(a[7], r, "integrator_q", band=True, window=ZOOM)
    limit = runs[0].case.summary["parameters"]["Is_max"]
    a[2].axhline(limit, color="#a33232", ls=":", lw=1)
    a[3].axhline(0, color=".5", lw=.8)
    dlimit = float(runs[0].case.curve("Ud_limit", "y")[0])
    for sign in (-1, 1):
        a[4].axhline(sign*dlimit, color="#a33232", ls=":", lw=1)
    for i in (0, 1, 2):
        component_legend(a[i], [("Фактический ток", "-"), ("Окончательное задание", "--")],
                         loc="lower left" if i in (1, 2) else "best")
    for index, r in enumerate(runs):
        point = r.case.summary.get("windows", {}).get("decel", {}).get("atPeakCurrent", {})
        time = point.get("time_s")
        if time is None or not ZOOM[0] <= time <= ZOOM[1]:
            continue
        tag = "FF вкл." if r.case.spec["ffEnabled"] else "FF выкл."
        a[2].plot(time, point["Iabs_physical"], "o", color=r.color, ms=4, zorder=5)
        for key, marker in (("Iq_physical", "o"), ("Iqref", "s")):
            a[1].plot(time, point[key], marker, color=r.color, ms=4,
                      markerfacecolor="white" if key == "Iqref" else r.color, zorder=5)
        box = {"facecolor": "white", "edgecolor": "none", "alpha": .8, "pad": 1}
        a[2].text(.02, .97-index*.12,
                  f"{tag}: native Imax={point['Iabs_physical']:.1f} А при {time:.6f} с",
                  transform=a[2].transAxes, va="top", fontsize=8, color=r.color, bbox=box)
        a[1].text(.02, .97-index*.12,
                  f"{tag}, при Imax: Iq={point['Iq_physical']:.1f}; Iqref={point['Iqref']:.1f} А",
                  transform=a[1].transAxes, va="top", fontsize=8, color=r.color, bbox=box)
    lo, hi = a[1].get_ylim()
    a[1].set_ylim(min(lo, -10), hi)
    component_legend(a[3], [("Ψ + Ld·Id", "-"), ("Ψ + Ld·Idref", "--")])
    component_legend(a[4], [("Ud после ограничения", "-"), ("Ud raw", "--"),
                            (f"±Ud_limit = ±{dlimit:.2f} В", ":")])
    component_legend(a[5], [("Uq после ограничения", "-"), ("Uq raw", "--"),
                            ("±Uq_limit(t)", ":")])
    labels = ["Id, А", "Iq, А", "Модуль тока, А", "Знаковый d-поток, мВб",
              "Напряжение d, В", "Напряжение q, В", "Состояние PI d, В", "Состояние PI q, В"]
    for ax, label in zip(a, labels):
        base(ax, label, ZOOM)
    return finish(fig, axes, runs, "Gain15 = 1: торможение, токи и напряжения",
                  out / "02_decel_tracking.png",
                  "Маркеры Imax и подписи в этой точке — native-данные. Ud_limit — отдельный d-предел; Uq_limit(t) — оставшийся q-бюджет.")


def decel_control(runs, out):
    fig, axes = plt.subplots(3, 2, figsize=(16, 11), sharex=True)
    a = axes.ravel()
    for r in runs:
        draw(a[0], r, "FF_applied", ":", scale=1000, window=ZOOM)
        draw(a[0], r, "trim_state", "--", scale=1000, window=ZOOM)
        draw(a[0], r, "psi_cmd", scale=1000, window=ZOOM)
        draw(a[1], r, "e_norm", band=True, window=ZOOM)
        for index, axis in ((2, "d"), (3, "q")):
            draw(a[index], r, f"PI_{axis}_limited", band=True, window=ZOOM)
            draw(a[index], r, f"PI_{axis}_raw", "--", band=True, window=ZOOM)
        draw(a[4], r, "Iqref", window=ZOOM)
        draw(a[4], r, "Iq_curLim", "--", window=ZOOM)
        draw(a[4], r, "Iq_voltage_limit_after_gain15", ":", window=ZOOM)
        draw(a[5], r, "error_d_physical", band=True, window=ZOOM)
        draw(a[5], r, "error_q_physical", "--", band=True, window=ZOOM)
    component_legend(a[0], [("ψcmd", "-"), ("Состояние trim", "--"), ("FF применённый", ":")])
    for i in (2, 3):
        component_legend(a[i], [("Выход PI после ограничения", "-"), ("PI raw", "--")])
    component_legend(a[4], [("Iqref окончательное", "-"), ("Токовый бюджет q", "--"),
                            ("Бюджет q по напряжению × Gain15", ":")])
    component_legend(a[5], [("Id − Idref", "-"), ("Iq − Iqref", "--")])
    for i in (1, 5):
        a[i].axhline(0, color=".5", lw=.8)
    labels = ["Команда ослабления, мВб", "Нормированная ошибка U", "PI оси d, В",
              "PI оси q, В", "Задание и бюджеты q, А", "Ошибка токов, А"]
    for ax, label in zip(a, labels):
        base(ax, label, ZOOM)
    return finish(fig, axes, runs, "Gain15 = 1: торможение, ограничители и подстройка",
                  out / "03_decel_control.png",
                  "Iq_voltLim в архиве записан до Gain15; здесь показан после фактического коэффициента из configuration.json.")


def write_csv(path, rows):
    if not rows:
        return
    columns = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def native_tables(runs, out):
    case_rows, window_rows, aw_rows, snapshot_rows = [], [], [], []
    case_fields = {
        "native_Ipeak_A": "nativePeakCurrent", "max_Iref_A": "maxReferenceCurrent",
        "I_over_Ismax_s": "currentOver420.total_s", "I_over_1p05Ismax_s": "currentOver441.total_s",
        "negative_Iq_s": "negativeIq.total_s", "q_ref_limited_s": "qReferenceLimited.total_s",
        "d_saturation_s": "saturation.d.total_s", "q_saturation_s": "saturation.q.total_s",
        "torque_reconstruction_residual_Nm": "nativeTorqueReconstructionResidual"}
    window_fields = {
        "Ipeak_A": "Iabs_physical.max", "Iref_peak_A": "Iref_abs.max",
        "Idmean_sampled_A": "Id.mean", "Iqmean_sampled_A": "Iq.mean",
        "Idref_mean_A": "Idref.mean", "Iqref_mean_A": "Iqref.mean",
        "ed_rms_A": "error_d_physical.rms", "eq_rms_A": "error_q_physical.rms",
        "ed_maxabs_A": "error_d_physical.maxAbs", "eq_maxabs_A": "error_q_physical.maxAbs",
        "Pmean_W": "P_mech.mean", "Tmean_Nm": "torque.mean", "Terror_rms_Nm": "torque_error.rms",
        "mechanical_energy_J": "P_mech.integral", "Uraw_max_V": "Uabs_raw.max",
        "Ud_mean_V": "Ud.mean", "Uq_mean_V": "Uq.mean", "Uq_limit_min_V": "Uq_limit.min",
        "PI_d_clipping_maxabs_V": "PI_d_clipping.maxAbs",
        "PI_q_clipping_maxabs_V": "PI_q_clipping.maxAbs",
        "integrator_d_min_V": "integrator_d.min", "integrator_d_max_V": "integrator_d.max",
        "integrator_q_min_V": "integrator_q.min", "integrator_q_max_V": "integrator_q.max",
        "trim_state_min_Wb": "trim_state.min", "trim_state_max_Wb": "trim_state.max",
        "psi_cmd_min_Wb": "psi_cmd.min", "psi_cmd_max_Wb": "psi_cmd.max",
        "enorm_min": "e_norm.min", "enorm_max": "e_norm.max",
        "native_peak_time_s": "atPeakCurrent.time_s"}
    aw_fields = ("Ki", "nominalTs_s", "integratorMethod", "configuredAntiWindupMode",
                 "initial", "final", "comparedStepCount", "saturatedStepCount",
                 "deepeningSaturationStepCount", "deepeningSaturationNearZeroStepCount",
                 "nativeStepCountNearTs", "nativeStepCountNearHalfTs", "nativeStepCountOther",
                 "deepeningSaturationDelta.maxAbs", "unsaturatedDelta.maxAbs",
                 "idealStepResidual.previous_error.rms", "idealStepResidual.current_error.rms",
                 "idealStepResidual.next_error.rms", "unsaturatedIdealStepResidual.current_error.rms")
    for run in runs:
        s = run.case.summary
        prefix = {"id": run.case.id, "ff_enabled": run.case.spec["ffEnabled"],
                  "ff_gain": run.case.spec["ffGain"], "q_voltage_gain": float(run.configuration["qVoltageGain"])}
        case_rows.append({**prefix, **{key: native_value(s, path) for key, path in case_fields.items()}})
        for name, window in s["windows"].items():
            base_row = {**prefix, "window": name, "from_s": window["from_s"], "to_s": window["to_s"]}
            window_rows.append({**base_row, **{key: native_value(window, path) for key, path in window_fields.items()}})
            for axis in ("d", "q"):
                aw = window.get("antiwindup", {}).get(axis, {})
                aw_rows.append({**base_row, "axis": axis,
                                **{key: native_value(aw, key) for key in aw_fields}})
        for point in s.get("sampleSnapshots", []):
            snapshot_rows.append({**prefix, **{key: value for key, value in point.items()
                                               if isinstance(value, (int, float, str, bool))}})
    write_csv(out / "native_cases.csv", case_rows)
    write_csv(out / "native_windows.csv", window_rows)
    write_csv(out / "native_antiwindup.csv", aw_rows)
    write_csv(out / "native_snapshots.csv", snapshot_rows)
    payload = {"origin": "Native runner summaries; no metric calculated from display bins",
               "case_rows": case_rows, "window_rows": window_rows,
               "native_summaries": {r.case.id: r.case.summary for r in runs},
               "configurations": {r.case.id: r.configuration for r in runs}}
    (out / "metrics.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def approximate_events(run):
    """Held display samples locate events approximately, never replace native durations."""
    c = run.case
    mask = (c.t >= 2.0) & (c.t <= ZOOM[1])
    t = c.t[mask]
    p = c.summary["parameters"]
    conditions = {
        "physical_current_above_Ismax": c.curve("Iabs_physical", "y")[mask] > p["Is_max"],
        "reference_current_above_Ismax": c.curve("Iref_abs", "y")[mask] > p["Is_max"],
        "signed_physical_d_flux_negative": c.curve("flux_d_signed", "y")[mask] < 0,
        "signed_reference_d_flux_negative": c.curve("flux_d_reference", "y")[mask] < 0,
        "final_Iqref_at_least_99pct_external_request": c.curve("Iqref", "y")[mask] >= .99*c.curve("Iq_request", "y")[mask],
        "absolute_Idref_at_most_1A": np.abs(c.curve("Idref", "y")[mask]) <= 1,
    }
    result = {}
    for name, condition in conditions.items():
        hits = np.flatnonzero(condition)
        if not len(hits):
            result[name] = {"observed": False}
        else:
            index = int(hits[0])
            result[name] = {"observed": True, "first_grid_time_s": float(t[index]),
                            "already_true_at_window_start": index == 0,
                            "bracket_s": [float(t[max(0, index-1)]), float(t[index])]}
    return {"id": c.id, "window_s": [2.0, ZOOM[1]], "events": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    args = parser.parse_args()
    prep = json.loads((args.root / "preparation.json").read_text())
    source = args.root / "source_gain1.slx"
    contract = voltage_limit_contract({"frozenSource": str(source),
                                       "sourceSha256": prep["modifiedSourceSha256"]}, args.root)
    contract["correction"] = (
        "Inherited logging-name clarification from the earlier qs_test study: raw Ulim is the "
        "d-axis limit, not the voltage-circle radius. Gain15=1 figures use the correct meaning "
        "from their first release; no correction to these simulations or native metrics is implied.")
    with ZipFile(source) as archive:
        root_xml = ET.fromstring(archive.read("simulink/systems/system_root.xml"))
    gain_block = root_xml.find("./Block[@Name='Gain15'][@BlockType='Gain']")
    if gain_block is None:
        raise ValueError("The frozen source has no Gain15 gain block")
    gain_text = gain_block.findtext("./P[@Name='Gain']")
    # SLX omits this parameter at the Gain block's default value of 1.
    # Preparation records MATLAB get_param, and every run configuration is
    # checked independently below, so omission is not the sole evidence.
    q_gain = float(gain_text) if gain_text is not None else 1.0
    if q_gain != 1 or float(prep["newGain15"]) != q_gain:
        raise ValueError("This comparison requires verified Gain15=1")
    args.out.mkdir(parents=True, exist_ok=True)
    args.data.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})
    runs, pending, failed, issues, checks = [], [], [], [], []
    for spec in prep["cases"]:
        folder = args.root / spec["id"]
        paths = [folder / name for name in ("summary.json", "curves.mat", "configuration.json")]
        if not all(path.exists() for path in paths):
            failure_path = folder / "failure.json"
            if failure_path.exists():
                failed.append({"id": spec["id"], **json.loads(failure_path.read_text())})
            else:
                pending.append(spec["id"])
            continue
        try:
            summary = json.loads(paths[0].read_text())
            config = json.loads(paths[2].read_text())
            data = loadmat(paths[1], simplify_cells=True)
        except (OSError, ValueError) as exc:
            pending.append(spec["id"])
            issues.append({"id": spec["id"], "reason": str(exc)})
            continue
        if not (summary.get("completed") and summary.get("finite") and summary.get("status") == "completed"):
            raise ValueError(f"{spec['id']}: native result is incomplete or nonfinite")
        if summary["sourceSha256"] != prep["modifiedSourceSha256"]:
            raise ValueError(f"{spec['id']}: source SHA mismatch")
        fields = ("id", "ffEnabled", "ffGain", "parameterMode", "deltaLd", "deltaLq", "deltaPsi", "deltaRs")
        if any(summary["spec"][key] != spec[key] for key in fields):
            raise ValueError(f"{spec['id']}: scenario differs from preparation")
        if not all(summary["invariants"].values()):
            raise ValueError(f"{spec['id']}: runner invariant failed")
        if float(config["qVoltageGain"]) != q_gain or float(config["dVoltageMarginGain"]) != contract["d_axis_fraction"]:
            raise ValueError(f"{spec['id']}: voltage gains differ from frozen source")
        t = np.asarray(data["t"], dtype=float).reshape(-1)
        if not np.all(np.isfinite(t)) or not np.all(np.diff(t) > 0):
            raise ValueError(f"{spec['id']}: invalid display time grid")
        c = Case(spec, summary, t, data["traces"])
        checks.append(add_voltage_limit_curves(c, contract))
        run = Run(c, config)
        add_derived_curves(run)
        runs.append(run)
    figures = []
    if len(runs) == len(prep["cases"]):
        figures = [overview(runs, args.out), decel_tracking(runs, args.out),
                   decel_control(runs, args.out), entry_zoom(runs, args.out)]
    native_tables(runs, args.data)
    events = {"method": "Approximate first detections in held compact samples at 0.25 ms spacing; brackets are display-grid brackets, not exact native event times",
              "thresholds": "Only descriptive event definitions, not acceptance criteria",
              "native_peak_times": "Use native_summaries.<id>.windows.<window>.atPeakCurrent.time_s in metrics.json",
              "cases": [approximate_events(run) for run in runs]}
    (args.data / "events_approximate.json").write_text(json.dumps(events, ensure_ascii=False, indent=2) + "\n")
    metadata = {"source_sha256": prep["modifiedSourceSha256"], "qVoltageGain": q_gain,
                "qVoltageGain_source": "SLX Gain15 (omitted Gain means default 1), preparation.newGain15 and each run configuration.qVoltageGain",
                "Kpsi_by_case": {r.case.id: float(r.configuration["Kpsi"]) for r in runs},
                "profile_time": prep["profileTime"], "profile_speed": prep["profileSpeed"],
                "completed": [r.case.id for r in runs], "pending": pending,
                "failed": failed, "issues": issues,
                "comparison_complete": len(runs) == len(prep["cases"]), "figures": figures,
                "voltage_limit_contract": contract, "voltage_limit_checks": checks,
                "plot_method": {"line": "sample-weighted bin mean, 0.25 ms",
                                "band": "min-max of original samples in each bin",
                                "flux": "signed Psi_actual + Ld_actual*Id, a linear display transform; no absolute value",
                                "q_voltage_limit": "archived Iq_voltLim multiplied by configuration.qVoltageGain",
                                "native_metrics": "Native time-weighted windows and native antiwindup diagnostics copied from summary.json",
                                "snapshots": "Runner native snapshots retain requested and actual sample times plus alignmentMethods in metrics.json",
                                "antiwindup": "Diagnostic state increments and clipping only; no clamping pass/fail inferred",
                                "entry_zoom": "Separate time windows: FFoff 1.535-1.543 s; FFon 1.583-1.592 s. Vertical markers come from native negative-PI-saturation intervals >=1 ms; bin curves do not support precise oscillation-frequency estimates",
                                "acceptance": "No drive acceptance criteria introduced"}}
    (args.data / "analysis_manifest.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"completed": len(runs), "pending": len(pending),
                      "failed": len(failed), "issues": len(issues), "figures": len(figures)}))


if __name__ == "__main__":
    main()
