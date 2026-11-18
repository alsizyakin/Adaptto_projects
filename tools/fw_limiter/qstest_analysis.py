#!/usr/bin/env python3
"""Plot compact QS-test comparisons; all reported metrics come from native summaries.

No simulation is performed. Run repeatedly as cases finish:
  python3 tools/fw_limiter/qstest_analysis.py --root tmp/qstest_factors_20261116 \
      --out docs/img/control_fixes/qstest_factors_20261116 \
      --data docs/data/control_fixes/qstest_factors_20261116
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
from collections import OrderedDict
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.io import loadmat


@dataclass
class Case:
    spec: dict
    summary: dict
    t: np.ndarray
    traces: dict

    @property
    def id(self):
        return self.spec["id"]

    @property
    def label(self):
        return self.spec.get("label", self.id)

    def curve(self, name, statistic="mean"):
        item = self.traces.get(name)
        if not isinstance(item, dict) or statistic not in item:
            return None
        y = np.asarray(item[statistic], dtype=float)
        if y.size != self.t.size:
            raise ValueError(f"{self.id}/{name}/{statistic}: expected scalar trace")
        return y.reshape(-1)


def native_value(summary, dotted):
    x = summary
    for key in dotted.split("."):
        if not isinstance(x, dict) or key not in x:
            return None
        x = x[key]
    if isinstance(x, (int, float, bool, str)):
        return x
    return None


def voltage_limit_contract(manifest, root):
    """Verify the frozen source before interpreting the historically named Ulim."""
    source = Path(manifest["frozenSource"])
    if not source.exists():
        source = root / source.name
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    if digest != manifest["sourceSha256"]:
        raise ValueError("Frozen source SHA differs from the simulation manifest")
    with ZipFile(source) as archive:
        vector = ET.fromstring(archive.read("simulink/systems/system_1925.xml"))
        qlimit = ET.fromstring(archive.read("simulink/systems/system_2010.xml"))

    def value(system, sid, parameter):
        block = system.find(f"./Block[@SID='{sid}']")
        if block is None:
            raise ValueError(f"Voltage-limit source block SID {sid} is missing")
        return block.findtext(f"./P[@Name='{parameter}']")

    def edges(system):
        return {(line.findtext("./P[@Name='Src']"), destination.text)
                for line in system.findall("./Line")
                for destination in line.findall(".//P[@Name='Dst']")}

    fraction = float(value(vector, "2660", "Gain"))
    if not 0 < fraction <= 1:
        raise ValueError("Unsupported d-axis voltage fraction")
    if (value(vector, "1963", "Gain") != "mMaxCurrent/sqrt(3)" or
            value(qlimit, "2013", "Gain") != "mMaxCurrent/sqrt(3)" or
            value(vector, "1956", "GotoTag") != "Ud" or
            value(vector, "1942", "GotoTag") != "Ud" or
            value(vector, "1944", "GotoTag") != "VDC" or
            value(vector, "1954", "GotoTag") != "VDC" or
            value(qlimit, "2020", "Inputs") != "-+|"):
        raise ValueError("Voltage-limit source semantics have changed")
    expected_edges = {("2660#out:1", "1963#in:1"),
                      ("1944#out:1", "2660#in:1"),
                      ("1956#out:1", "2010#in:1"),
                      ("1954#out:1", "2010#in:2"),
                      ("1942#out:1", "2024#in:1")}
    if not expected_edges <= edges(vector):
        raise ValueError("Voltage-limit source connections have changed")
    return {
        "verified_source": str(source), "source_sha256": digest,
        "raw_Ulim_meaning": "d-axis voltage limit, not total voltage-vector limit",
        "raw_Ulim_source": "VectorBase/Gain, SID 1963",
        "d_axis_fraction": fraction,
        "fraction_source": "VectorBase/Gain1, SID 2660",
        "total_limit_source": "VectorBase/UqLimiter/Gain5, SID 2013",
        "total_limit_formula": "Umax_total = raw Ulim / d_axis_fraction = VDC*mMaxCurrent/sqrt(3)",
        "q_limit_formula": "sqrt(max(Umax_total^2-Ud^2, 0.001))",
        "q_limit_floor_V2": float(value(qlimit, "2017", "LowerLimit")),
        "plot_aliases": {"Ud_limit": "raw Ulim", "Umax_total": "raw Ulim / d_axis_fraction"},
        "correction": "Earlier plots labelled raw Ulim as the total limit; regenerated plots distinguish Ud_limit and Umax_total. Simulation data and native performance metrics are unchanged.",
    }


def add_voltage_limit_curves(case, contract):
    """Add exact positive linear rescaling of the stored d-limit, not hypot of bin means."""
    fraction = contract["d_axis_fraction"]
    raw = case.traces["Ulim"]
    case.traces["Ud_limit"] = raw
    case.traces["Umax_total"] = {
        key: np.asarray(value, dtype=float) / fraction for key, value in raw.items()}
    parameters = case.summary["parameters"]
    expected = parameters["VDC"] * parameters["mMaxCurrent"] / np.sqrt(3)
    d_residual = max(float(np.max(np.abs(np.asarray(raw[key], dtype=float)
                                        - fraction*expected)))
                     for key in ("y", "mean", "min", "max"))
    # y contains time-aligned held values. Hypot of separate bin means would
    # not preserve the nonlinear circle identity and is deliberately not used.
    reconstructed = np.hypot(case.curve("Ud", "y"), case.curve("Uq_limit", "y"))
    circle_residual = float(np.max(np.abs(reconstructed - expected)))
    if max(d_residual, circle_residual) > .001:
        raise ValueError(f"{case.id}: compact voltage signals disagree with verified source")
    return {
        "id": case.id, "Umax_total_model_V": float(expected),
        "Ud_limit_model_V": float(fraction*expected),
        "compact_Ud_limit_model_residual_V": d_residual,
        "compact_hypot_Ud_Uq_limit_residual_V": circle_residual,
        "representation_check_tolerance_V": .001,
        "check_scope": "compact float32 held values and d-limit bin extrema; not a new drive acceptance threshold",
    }


def row_from_native(case):
    s, spec = case.summary, case.spec
    row = {k: spec.get(k) for k in (
        "id", "group", "label", "parameterMode", "ffGain", "ffEnabled",
        "deltaLd", "deltaLq", "deltaPsi", "deltaRs")}
    row["status"] = s.get("status")
    mapping = {
        "native_peak_current_A": "nativePeakCurrent",
        "sampled_peak_current_A": "sampledPeakCurrent",
        "max_reference_current_A": "maxReferenceCurrent",
        "torque_reconstruction_residual_Nm": "nativeTorqueReconstructionResidual",
        "current_over420_total_s": "currentOver420.total_s",
        "current_over441_total_s": "currentOver441.total_s",
        "current_over441_longest_s": "currentOver441.longest_s",
        "q_reference_limited_total_s": "qReferenceLimited.total_s",
        "negative_iq_total_s": "negativeIq.total_s",
        "negative_iq_longest_s": "negativeIq.longest_s",
        "ed_over100_total_s": "tracking.d_over_100A.total_s",
        "eq_over100_total_s": "tracking.q_over_100A.total_s",
        "ed_over100_longest_s": "tracking.d_over_100A.longest_s",
        "eq_over100_longest_s": "tracking.q_over_100A.longest_s",
        "ed_over10_total_s": "tracking.d_over_10A.total_s",
        "eq_over10_total_s": "tracking.q_over_10A.total_s",
        "d_saturation_total_s": "saturation.d.total_s",
        "q_saturation_total_s": "saturation.q.total_s",
        "d_positive_saturation_total_s": "saturation.d_positive.total_s",
        "d_negative_saturation_total_s": "saturation.d_negative.total_s",
        "q_positive_saturation_total_s": "saturation.q_positive.total_s",
        "q_negative_saturation_total_s": "saturation.q_negative.total_s",
        "elapsed_s": "elapsed_s",
        "compact_bytes": "compactBytes",
    }
    for column, path in mapping.items():
        row[column] = native_value(s, path)
    stats = {
        "Ipeak_A": "Iabs_physical.max",
        "Idmean_A": "Id.mean",
        "Iqmean_A": "Iq.mean",
        "Iqref_mean_A": "Iqref.mean",
        "ed_rms_A": "error_d_physical.rms",
        "eq_rms_A": "error_q_physical.rms",
        "ed_maxabs_A": "error_d_physical.maxAbs",
        "eq_maxabs_A": "error_q_physical.maxAbs",
        "Tmean_Nm": "torque.mean",
        "Tmin_Nm": "torque.min",
        "Tmax_Nm": "torque.max",
        "T_error_rms_Nm": "torque_error.rms",
        "T_error_maxabs_Nm": "torque_error.maxAbs",
        "T_ripple_rms_Nm": "torque.rmsAc",
        "Tref_mean_Nm": "torque_ref_actual_machine.mean",
        "Pmean_W": "P_mech.mean",
        "Pmin_W": "P_mech.min",
        "Pmax_W": "P_mech.max",
        "P_ripple_rms_W": "P_mech.rmsAc",
        "mechanical_energy_J": "P_mech.integral",
        "Pelectric_mean_W": "P_elec.mean",
        "electrical_energy_J": "P_elec.integral",
        "Uraw_max_V": "Uabs_raw.max",
        "Psi_used_mean_Wb": "Psi_used.mean",
        "Lq_used_mean_H": "Lq_used.mean",
        "enorm_mean": "e_norm.mean",
    }
    for window in ("all", "after_start", "hold104", "hold512", "hold832", "hold50",
                   "ramp104", "ramp512", "ramp832", "decel"):
        for bound in ("from_s", "to_s"):
            row[f"{window}_{bound}"] = native_value(s, f"windows.{window}.{bound}")
        for column, path in stats.items():
            row[f"{window}_{column}"] = native_value(s, f"windows.{window}.{path}")
    return row


def color_for(case, index):
    if case.spec.get("group") == "parameter" and "_m20" in case.id:
        return "#1874b4"
    if case.spec.get("group") == "parameter" and "_p20" in case.id:
        return "#ce3d37"
    return ["#1976b5", "#d47a16", "#198550", "#8c4dab"][index % 4]


def curve(ax, case, name, color, label=None, scale=1.0, envelope=False,
          style="-", width=1.4, statistic="mean"):
    y = case.curve(name, statistic)
    if y is None:
        return False
    ax.plot(case.t, y*scale, style, color=color, label=label, lw=width)
    if envelope:
        lo, hi = case.curve(name, "min"), case.curve(name, "max")
        if lo is not None and hi is not None:
            ax.fill_between(case.t, lo*scale, hi*scale, color=color,
                            alpha=0.10, linewidth=0)
    return True


def axis_base(ax, ylabel, reference):
    ax.set_ylabel(ylabel)
    ax.grid(alpha=0.25)
    ax.set_xlim(float(reference.t[0]), float(reference.t[-1]))
    for point in (0.1, 0.5, 1.0, 1.05, 1.5, 1.6, 2.0, 2.1):
        ax.axvline(point, color="0.6", lw=0.6, alpha=0.3)


def save(fig, path, note, legends=True):
    legend_rows = 0
    if legends:
        handles, labels = [], []
        for ax in fig.axes:
            h, l = ax.get_legend_handles_labels()
            for handle, label in zip(h, l):
                if label and label not in labels:
                    handles.append(handle)
                    labels.append(label)
        if handles:
            columns = min(3, len(labels))
            legend_rows = (len(labels) + columns - 1) // columns
            fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, .955),
                       ncol=columns, fontsize=8.5, frameon=False)
    fig.text(.5, .012, note, ha="center", va="bottom", fontsize=9)
    # Reserve a separate line of headroom for each extra legend row. This
    # also leaves room for the local titles on the transient-window panels.
    top = .90 - .02 * max(0, legend_rows - 1) if legends else .95
    fig.subplots_adjust(top=top, bottom=.065,
                        hspace=.24, wspace=.21)
    fig.savefig(path, dpi=140)
    plt.close(fig)


def reference_plot(ref, out):
    fig, axes = plt.subplots(4, 2, figsize=(16, 13), sharex=True)
    ax = axes.ravel()
    fig.suptitle("Эталон: номинальная машина, оценки отключены, FF = 0,66",
                 y=.992, fontsize=16)
    curve(ax[0], ref, "speed", "k", "ω")
    curve(ax[1], ref, "Id_physical", "k", "Id", envelope=True)
    curve(ax[1], ref, "Idref", "#777777", "Idref", style="--")
    curve(ax[2], ref, "Iq_physical", "k", "Iq", envelope=True)
    curve(ax[2], ref, "Iqref", "#777777", "Iqref", style="--")
    curve(ax[2], ref, "Iq_request", "#b23b32", "Внешний q-запрос", style=":")
    curve(ax[3], ref, "Iabs_physical", "k", "|I| физический", envelope=True)
    curve(ax[3], ref, "Iref_abs", "#777777", "|Iref|", style="--")
    current_limit = ref.summary.get("parameters", {}).get("Is_max", 420)
    ax[3].axhline(current_limit, label=f"Is,max = {current_limit:g} А",
                  color="#b23b32", ls=":", lw=1)
    curve(ax[4], ref, "P_mech", "k", "Pмех", scale=.001, envelope=True)
    curve(ax[5], ref, "torque", "k", "T физический", envelope=True)
    curve(ax[5], ref, "torque_ref_actual_machine", "#777777", "Tref по фактической машине",
          style="--")
    curve(ax[6], ref, "Uabs_raw", "#b23b32", "|Uraw|", envelope=True)
    curve(ax[6], ref, "Uabs", "#196fa3", "|U| после ограничения")
    curve(ax[6], ref, "Umax_total", "k", "Umax общий", style="--")
    curve(ax[6], ref, "Ud_limit", "0.5", "Ud_limit", style="-.")
    curve(ax[6], ref, "Ufw", "#198550", "UFW", style=":")
    ulim = ref.curve("Umax_total")
    if ulim is not None:
        zoom_max = 1.3 * np.nanmax(ulim)
        raw_max = ref.curve("Uabs_raw", "max")
        if raw_max is not None and np.nanmax(raw_max) > 2 * zoom_max:
            inset = ax[6].inset_axes([.13, .46, .38, .40])
            curve(inset, ref, "Uabs_raw", "#b23b32", envelope=True, width=.7)
            curve(inset, ref, "Umax_total", "k", style="--", width=.7)
            inset.set_title("Полный размах, В", fontsize=8)
            inset.tick_params(labelsize=7)
            inset.grid(alpha=.2)
            ax[6].set_ylim(0, zoom_max)
    curve(ax[7], ref, "FF_raw", "0.5", "FF сырой", scale=1000, style=":")
    curve(ax[7], ref, "FF_applied", "#d47a16", "FF применённый", scale=1000)
    curve(ax[7], ref, "trim_state", "#198550", "Состояние trim", scale=1000)
    curve(ax[7], ref, "psi_cmd", "k", "Полная команда ψ", scale=1000)
    labels = ["ωm, рад/с", "Id, А", "Iq, А", "Модуль тока, А",
              "Pмех, кВт", "Момент, Н·м", "Напряжение, В", "Команда, мВб"]
    for a, label in zip(ax, labels):
        axis_base(a, label, ref)
        a.legend(fontsize=8, loc="best")
    for a in axes[-1]:
        a.set_xlabel("Время, с")
    path = out / "01_reference.png"
    save(fig, path,
         "Линии: средние по бинам 0,25 мс; полупрозрачная полоса: min–max исходных выборок. "
         "Метрики рассчитаны отдельно по исходной записи.", legends=False)
    return path.name


def overlay_plot(ref, variants, name, title, out):
    signals = [
        ("Iabs_physical", "Физический модуль тока, А", 1, True),
        ("P_mech", "Механическая мощность, кВт", .001, True),
        ("torque", "Физический момент, Н·м", 1, True),
        ("Iqref", "Окончательное задание q, А", 1, False),
        ("Id_physical", "Физический Id, А", 1, True),
        ("Iq_physical", "Физический Iq, А", 1, True),
        ("error_d_physical", "Id − Idref, А", 1, True),
        ("error_q_physical", "Iq − Iqref, А", 1, True),
    ]
    fig, axes = plt.subplots(4, 2, figsize=(16, 13), sharex=True)
    fig.suptitle(title, y=.992, fontsize=15)
    for ax, (signal, ylabel, scale, env) in zip(axes.ravel(), signals):
        curve(ax, ref, signal, "k", "Эталон C, FF 0,66",
              scale=scale, envelope=env, width=1.8)
        for i, case in enumerate(variants):
            curve(ax, case, signal, color_for(case, i), case.label,
                  scale=scale, envelope=env)
        axis_base(ax, ylabel, ref)
    axes[1, 1].axhline(300, color="0.5", ls=":", lw=.8)
    for ax in axes[-1]:
        ax.set_xlabel("Время, с")
    path = out / f"{name}_overlay.png"
    save(fig, path,
         "Среднее по бину 0,25 мс и min–max исходных выборок. "
         "Изменение физического момента относительно эталона само по себе не является ошибкой регулирования.")
    return path.name


def difference_plot(ref, variants, name, title, out):
    signals = [
        ("Iabs_physical", "Δ физического |I|, А", 1),
        ("P_mech", "Δ механической мощности, кВт", .001),
        ("torque", "Δ физического момента, Н·м", 1),
        ("Iqref", "Δ окончательного Iqref, А", 1),
        ("Id_physical", "Δ физического Id, А", 1),
        ("Iq_physical", "Δ физического Iq, А", 1),
    ]
    fig, axes = plt.subplots(3, 2, figsize=(16, 10), sharex=True)
    fig.suptitle(title + ": разность относительно эталона", y=.992, fontsize=15)
    for ax, (signal, ylabel, scale) in zip(axes.ravel(), signals):
        base = ref.curve(signal)
        ax.axhline(0, color="k", lw=1, label="Эталон: Δ = 0")
        if base is not None:
            for i, case in enumerate(variants):
                y = case.curve(signal)
                if y is not None:
                    # Interpolate the displayed bin means only; never derive native metrics here.
                    r = np.interp(case.t, ref.t, base, left=np.nan, right=np.nan)
                    ax.plot(case.t, (y-r)*scale, color=color_for(case, i),
                            label=case.label, lw=1.3)
        axis_base(ax, ylabel, ref)
    for ax in axes[-1]:
        ax.set_xlabel("Время, с")
    path = out / f"{name}_difference.png"
    save(fig, path,
         "Разность средних по бинам; это иллюстрация, не максимум мгновенной разности. "
         "Нативные экстремумы и временные метрики — в таблицах.")
    return path.name


def controls_plot(ref, variants, name, title, out):
    signals = [
        ("FF_applied", "Применённый FF, мВб", 1000),
        ("trim_state", "Состояние интегратора, мВб", 1000),
        ("psi_cmd", "Полная команда ψ, мВб", 1000),
        ("e_norm", "Нормированная ошибка U", 1),
        ("Psi_used", "Ψ, используемая в управлении, Вб", 1),
        ("Lq_used", "Lq, используемая в управлении, мкГн", 1e6),
        ("Uabs_raw", "Запрошенный модуль Uraw, В", 1),
        ("torque_error", "T − Tref фактической машины, Н·м", 1),
    ]
    fig, axes = plt.subplots(4, 2, figsize=(16, 13), sharex=True)
    fig.suptitle(title + ": управление и подстройка", y=.992, fontsize=15)
    for ax, (signal, ylabel, scale) in zip(axes.ravel(), signals):
        curve(ax, ref, signal, "k", "Эталон C, FF 0,66", scale=scale, width=1.8)
        for i, case in enumerate(variants):
            curve(ax, case, signal, color_for(case, i), case.label,
                  scale=scale, envelope=signal in {"torque_error", "Uabs_raw"})
        axis_base(ax, ylabel, ref)
    for ax in axes[-1]:
        ax.set_xlabel("Время, с")
    path = out / f"{name}_controls.png"
    save(fig, path, "Tref использует окончательные Idref/Iqref и истинные параметры каждой машины. "
         "Кривые — компактное представление; статистика — по исходным выборкам.")
    return path.name


def transient_plot(ref, variants, name, title, out):
    """Expose dynamic tracking beyond the initial Iq energisation transient."""
    windows = [(0.98, 1.12, "Разгон 104 → 512 рад/с"),
               (1.98, 2.15, "Снижение 832 → 50 рад/с")]
    signals = [("Iabs_physical", "Физический модуль тока, А", 1),
               ("error_q_physical", "Iq − Iqref, А", 1),
               ("Uabs_raw", "Запрошенный модуль Uraw, В", 1)]
    fig, axes = plt.subplots(3, 2, figsize=(16, 10), sharex="col")
    fig.suptitle(title + ": переходные процессы", y=.992, fontsize=15)
    all_cases = [(ref, "k", "Эталон C, FF 0,66")] + [
        (case, color_for(case, i), case.label) for i, case in enumerate(variants)]
    for col, (start, stop, heading) in enumerate(windows):
        axes[0, col].set_title(heading, fontsize=11)
        for row, (signal, ylabel, scale) in enumerate(signals):
            ax = axes[row, col]
            for case, color, label in all_cases:
                selected = (case.t >= start) & (case.t <= stop)
                subset = Case(case.spec, case.summary, case.t[selected], {
                    signal: {stat: np.asarray(case.traces[signal][stat])[selected]
                             for stat in ("mean", "min", "max")}})
                curve(ax, subset, signal, color, label, scale=scale, envelope=True)
            ax.set_xlim(start, stop)
            ax.set_ylabel(ylabel)
            ax.grid(alpha=.25)
            for point in (1, 1.05, 2, 2.1):
                if start < point < stop:
                    ax.axvline(point, color="0.6", lw=.6)
        axes[-1, col].set_xlabel("Время, с")
    path = out / f"{name}_transients.png"
    save(fig, path, "Увеличение фиксированных переходов; старт при t = 0 показан на общих графиках. "
         "Линии: средние по бинам, полоса: полный min–max внутри бина.")
    return path.name


def steady_zoom_plot(ref, variants, name, title, out):
    """Show deep-FW tracking and controller states on the same steady window."""
    start, stop = 1.7, 1.9
    signals = [("Id_physical", "Id и Idref, А", 1),
               ("Iq_physical", "Iq и Iqref, А", 1),
               ("Uabs_raw", "Запрошенный Uraw и общий Umax, В", 1),
               ("error_q_physical", "Iq − Iqref, А", 1),
               ("FF_applied", "Применённый FF, мВб", 1000),
               ("trim_state", "Состояние интегратора, мВб", 1000),
               ("e_norm", "Нормированная ошибка U", 1),
               ("P_mech", "Механическая мощность, кВт", .001)]
    fig, axes = plt.subplots(4, 2, figsize=(16, 13), sharex=True)
    fig.suptitle(title + ": полка 832 рад/с, увеличение", y=.992, fontsize=15)
    all_cases = [(ref, "k", "Эталон C, FF 0,66")] + [
        (case, color_for(case, i), case.label) for i, case in enumerate(variants)]
    for ax, (signal, ylabel, scale) in zip(axes.ravel(), signals):
        for case, color, label in all_cases:
            selected = (case.t >= start) & (case.t <= stop)
            requested = [signal]
            if signal in ("Id_physical", "Iq_physical"):
                requested.append("Idref" if signal == "Id_physical" else "Iqref")
            if signal == "Uabs_raw":
                requested.append("Umax_total")
            subset = Case(case.spec, case.summary, case.t[selected], {
                key: {stat: np.asarray(case.traces[key][stat])[selected]
                      for stat in ("mean", "min", "max")}
                for key in requested})
            curve(ax, subset, signal, color, label, scale=scale, envelope=True)
            for extra in requested[1:]:
                curve(ax, subset, extra, color, scale=scale, style="--", width=1)
        ax.set_xlim(start, stop)
        ax.set_ylabel(ylabel)
        ax.grid(alpha=.25)
    for ax in axes[-1]:
        ax.set_xlabel("Время, с")
    path = out / f"{name}_hold832.png"
    save(fig, path, "Токи: сплошная — физический ток, пунктир — окончательное задание; "
         "напряжение: пунктир — общий Umax. Линия — среднее по бину, полоса — min–max.")
    return path.name


def group_cases(cases):
    grouped = OrderedDict()
    by_id = {case.id: case for case in cases}
    anchor_ids = {
        "combo_Lq": ["Lq_p20_C_g066"],
        "combo_Lq_FF": ["Lq_p20_C_g066"],
    }
    titles = {
        "estimator": "Номинальная машина: включение оценщиков",
        "ff_gain": "Номинальная машина: множитель FF",
        "combination": "Сочетания ошибок и настроек",
        "combo_Lq": "Lq +20%: влияние оценщиков",
        "combo_Lq_FF": "Lq +20%: влияние множителя FF",
        "combo_user": "Сочетание ошибок пользователя: влияние оценщиков",
        "combo_highIch": "Ld −20%, Ψ +20%: влияние оценщиков",
    }
    for case in cases:
        group = case.spec.get("group", "other")
        if group == "reference":
            continue
        if group == "parameter":
            changed = [k[5:] for k in ("deltaLd", "deltaLq", "deltaPsi", "deltaRs")
                       if abs(float(case.spec.get(k, 0))) > 1e-12]
            key = "factor_" + changed[0] if len(changed) == 1 else "parameter_combined"
            title = f"Один фактор: {changed[0]} ±20%" if len(changed) == 1 else "Ошибки параметров"
        else:
            key = re.sub(r"[^a-zA-Z0-9_-]", "_", group)
            title = titles.get(group, group.replace("_", " "))
        if key not in grouped:
            grouped[key] = {"title": title, "cases": []}
        grouped[key]["cases"].append(case)
    result = []
    for key, value in grouped.items():
        anchors = [by_id[case_id] for case_id in anchor_ids.get(key, [])
                   if case_id in by_id]
        anchor_set = {case.id for case in anchors}
        variants = [case for case in value["cases"] if case.id not in anchor_set]
        per_chart = max(1, 4-len(anchors))
        chunks = [anchors + variants[i:i+per_chart]
                  for i in range(0, len(variants), per_chart)]
        for i, subset in enumerate(chunks):
            suffix = f"_{i+1:02d}" if len(chunks) > 1 else ""
            title = value["title"] + (f" — группа {i+1}" if len(chunks) > 1 else "")
            result.append((key + suffix, title, subset))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    args = parser.parse_args()
    manifest_path = args.root / "cases.json"
    manifest = json.loads(manifest_path.read_text())
    voltage_contract = voltage_limit_contract(manifest, args.root)
    args.out.mkdir(parents=True, exist_ok=True)
    args.data.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})
    complete, pending, failed, issues, voltage_checks = [], [], [], [], []
    for spec in manifest["cases"]:
        folder = args.root / spec["id"]
        summary_file, curve_file = folder / "summary.json", folder / "curves.mat"
        if not summary_file.exists() or not curve_file.exists():
            failure = folder / "failure.json"
            if failure.exists():
                failed.append({"id": spec["id"], **json.loads(failure.read_text())})
            else:
                pending.append(spec["id"])
            continue
        try:
            summary = json.loads(summary_file.read_text())
        except (OSError, json.JSONDecodeError) as exc:
            pending.append(spec["id"])
            issues.append({"id": spec["id"], "reason": "summary is not yet readable",
                           "detail": str(exc)})
            continue
        if not summary.get("completed") or summary.get("status") != "completed":
            failed.append({"id": spec["id"], "reason": "summary not completed"})
            continue
        if summary.get("sourceSha256") != manifest.get("sourceSha256"):
            issues.append({"id": spec["id"], "reason": "source hash differs from manifest"})
            continue
        if not summary.get("finite", False):
            issues.append({"id": spec["id"], "reason": "native signals are not all finite"})
            continue
        settings = ("id", "deltaLd", "deltaLq", "deltaPsi", "deltaRs",
                    "parameterMode", "ffGain", "ffEnabled")
        mismatches = [key for key in settings
                      if summary.get("spec", {}).get(key) != spec.get(key)]
        if mismatches:
            issues.append({"id": spec["id"], "reason": "case settings differ from manifest",
                           "fields": mismatches})
            continue
        failed_invariants = [key for key, value in summary.get("invariants", {}).items()
                             if value is not True]
        if failed_invariants:
            issues.append({"id": spec["id"], "reason": "runner invariants failed",
                           "fields": failed_invariants})
            continue
        try:
            data = loadmat(curve_file, simplify_cells=True)
        except (OSError, ValueError) as exc:
            pending.append(spec["id"])
            issues.append({"id": spec["id"], "reason": "curve file is not yet readable",
                           "detail": str(exc)})
            continue
        t = np.asarray(data["t"], dtype=float).reshape(-1)
        if not np.all(np.isfinite(t)) or not np.all(np.diff(t) > 0):
            raise ValueError(f"{spec['id']}: invalid plot time grid")
        case = Case(spec, summary, t, data["traces"])
        voltage_checks.append(add_voltage_limit_curves(case, voltage_contract))
        complete.append(case)
    ref = next((c for c in complete if c.id == manifest["reference"]), None)
    rows = [row_from_native(c) for c in complete]
    baseline = next((r for r in rows if r["id"] == manifest["reference"]), None)
    if baseline:
        for row in rows:
            for key in ("native_peak_current_A", "after_start_ed_rms_A",
                        "after_start_eq_rms_A", "hold104_Pmean_W",
                        "hold512_Pmean_W", "hold832_Pmean_W", "hold50_Pmean_W",
                        "hold832_Tmean_Nm", "hold832_T_error_rms_Nm"):
                x, b = row.get(key), baseline.get(key)
                row["delta_vs_reference_" + key] = (
                    x-b if isinstance(x, (int, float)) and isinstance(b, (int, float)) else None)
    (args.data / "metrics.json").write_text(
        json.dumps({"reference": manifest["reference"], "rows": rows}, ensure_ascii=False, indent=2) + "\n")
    if rows:
        columns = list(rows[0])
        with (args.data / "metrics.csv").open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)
    figures = []
    if ref:
        figures.append({"file": reference_plot(ref, args.out),
                        "kind": "reference", "cases": [ref.id]})
        for name, title, variants in group_cases(complete):
            caseids = [ref.id] + [c.id for c in variants]
            figures.append({"file": overlay_plot(ref, variants, name, title, args.out),
                            "kind": "overlay", "cases": caseids})
            figures.append({"file": difference_plot(ref, variants, name, title, args.out),
                            "kind": "difference_of_bin_means", "cases": caseids})
            figures.append({"file": transient_plot(ref, variants, name, title, args.out),
                            "kind": "transient_zoom", "cases": caseids})
            # This is a chart-selection rule, not an acceptance criterion.
            needs_zoom = name.startswith("factor_Lq") or any(
                (native_value(c.summary, "windows.hold832.error_q_physical.rms") or 0) > 10
                for c in variants)
            if needs_zoom:
                figures.append({"file": steady_zoom_plot(ref, variants, name, title, args.out),
                                "kind": "steady_zoom", "window_s": [1.7, 1.9],
                                "cases": caseids})
            if not name.startswith("factor_"):
                figures.append({"file": controls_plot(ref, variants, name, title, args.out),
                                "kind": "controls", "cases": caseids})
    metadata = {
        "source_manifest": str(manifest_path),
        "source_sha256": manifest.get("sourceSha256"),
        "reference": manifest["reference"],
        "expected_cases": len(manifest["cases"]),
        "completed_cases": [c.id for c in complete],
        "pending_cases": pending, "failed_cases": failed, "issues": issues,
        "figures": figures,
        "voltage_limit_correction": voltage_contract,
        "voltage_limit_checks": voltage_checks,
        "plot_method": {
            "line": "sample-weighted mean within each stored 0.25 ms bin",
            "envelope": "minimum and maximum of native samples in the bin",
            "difference": "difference of displayed bin means; not native extrema of differences",
            "metrics": "native-resolution, time-weighted statistics from summary.json only",
            "mean_current_columns": "Idmean_A and Iqmean_A use controller-sampled Id/Iq; peak current and per-window RMS/maxAbs tracking-error columns use physical phase-current reconstruction",
            "tracking_duration_columns": "Durations ed/eq_over10 and over100 use controller-sampled tracking errors, exactly as recorded by the runner",
            "duration_definitions": {
                "saturation": "abs(PI_raw - PI_limited) > 0.001 V, split by sign",
                "q_reference_limited": "abs(final Iqreq - external Iq_request) > 1e-6 A",
                "negative_iq": "physical Iq < -1 A",
                "current_over420": "physical current magnitude > configured Is_max (420 A)",
                "current_over441": "physical current magnitude > 1.05 * Is_max; diagnostic level only",
            },
            "energy": "signed native integral of P_mech and P_elec within each window; no efficiency is inferred from transient energy ratios",
            "torque_error": "measured torque minus formula using final current references and true parameters of each case",
            "acceptance": "No new pass/fail requirements or acceptance tolerances introduced",
            "steady_zoom_selection": "Lq factor group or a group with hold832 q-error RMS above 10 A; this only selects extra charts and is not an acceptance threshold",
            "dynamic_phase_markers_s": [0.1, 0.5, 1, 1.05, 1.5, 1.6, 2, 2.1],
        },
    }
    (args.data / "analysis_manifest.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"complete": len(complete), "pending": len(pending),
                      "failed": len(failed), "issues": len(issues),
                      "figures": len(figures), "reference_available": ref is not None}))


if __name__ == "__main__":
    main()
