#!/usr/bin/env python3
"""Static Id/Iq geometry for the nominal machine; no simulation is performed.

Reproduce: python3 tools/fw_limiter/iq_voltage_limit_geometry.py
The plotted voltage boundary is UFW, not the inverter's total Umax boundary.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
import numpy as np


P = {"Ld_H": .00031, "Lq_H": .000305, "Psi_Wb": .1024, "Rs_ohm": .02,
     "pole_pairs": 11, "VDC_V": 440., "mFW": .95, "Imax_A": 420.}
UFW = P["mFW"] * P["VDC_V"] / np.sqrt(3)
COLORS = {"circle": "#414141", "ideal": "#236db0", "resistive": "#c83e35",
          "projection": "#8050a5", "feasible": "#c4e3cc"}


def voltage(id_, iq, wm, resistance):
    we = P["pole_pairs"] * wm
    ud = resistance*np.asarray(id_) - we*P["Lq_H"]*np.asarray(iq)
    uq = resistance*np.asarray(iq) + we*(P["Psi_Wb"]+P["Ld_H"]*np.asarray(id_))
    return ud, uq


def geometry(wm, resistance):
    """i = c + UFW*A^-1*v, ||v||=1; maximize row q analytically."""
    we = P["pole_pairs"] * wm
    a = np.array([[resistance, -we*P["Lq_H"]],
                  [we*P["Ld_H"], resistance]], dtype=float)
    inverse = np.linalg.inv(a)
    center = -inverse @ np.array([0., we*P["Psi_Wb"]])
    top_direction = inverse[1, :] / np.linalg.norm(inverse[1, :])
    top = center + UFW * inverse @ top_direction
    angles = np.linspace(0, 2*np.pi, 8193)
    boundary = center[:, None] + UFW*inverse @ np.array([np.cos(angles), np.sin(angles)])
    ud, uq = voltage(boundary[0], boundary[1], wm, resistance)
    error = float(np.max(np.abs(np.hypot(ud, uq)-UFW)))
    return {"resistance_ohm": resistance, "center_A": center.tolist(),
            "top_vertex_A": top.tolist(), "top_vertex_current_magnitude_A": float(np.linalg.norm(top)),
            "top_vertex_voltage_magnitude_V": float(np.hypot(*voltage(*top, wm, resistance))),
            "boundary_voltage_residual_max_V": error}, boundary


def numerical_results():
    results, boundaries = [], {}
    for wm in (240., 832.):
        ideal, b0 = geometry(wm, 0.)
        resistive, br = geometry(wm, P["Rs_ohm"])
        qprojection = UFW/(P["pole_pairs"]*wm*P["Lq_H"])
        zero_d_voltage = float(np.hypot(*voltage(0, qprojection, wm, P["Rs_ohm"])))
        zero_q_voltage = float(np.hypot(*voltage(-P["Imax_A"], 0, wm, P["Rs_ohm"])))
        case = {"wm_rad_s": wm, "we_rad_s": P["pole_pairs"]*wm,
                "Iq_projection_R0_A": float(qprojection), "R0": ideal, "Rs": resistive,
                "counterexample_Id0_IqProjection": {
                    "id_A": 0., "iq_A": float(qprojection), "voltage_V": zero_d_voltage,
                    "inside_current_circle": bool(qprojection <= P["Imax_A"]),
                    "inside_voltage_ellipse": bool(zero_d_voltage <= UFW)},
                "point_IdMinus420_Iq0": {
                    "id_A": -P["Imax_A"], "iq_A": 0., "voltage_V": zero_q_voltage,
                    "voltage_R0_V": float(np.hypot(*voltage(-P["Imax_A"], 0, wm, 0))),
                    "inside_current_circle": True, "inside_voltage_ellipse": bool(zero_q_voltage <= UFW),
                    "Ud_V": float(voltage(-P["Imax_A"], 0, wm, P["Rs_ohm"])[0]),
                    "Uq_V": float(voltage(-P["Imax_A"], 0, wm, P["Rs_ohm"])[1])}}
        assert ideal["boundary_voltage_residual_max_V"] < 1e-9
        assert resistive["boundary_voltage_residual_max_V"] < 1e-9
        assert abs(ideal["top_vertex_A"][1]-qprojection) < 1e-9
        results.append(case)
        boundaries[wm] = (b0, br)
    assert results[0]["counterexample_Id0_IqProjection"]["inside_current_circle"]
    assert not results[0]["counterexample_Id0_IqProjection"]["inside_voltage_ellipse"]
    assert not results[1]["point_IdMinus420_Iq0"]["inside_voltage_ellipse"]
    return results, boundaries


def field(ax, case, boundaries, xlim, ylim):
    wm = case["wm_rad_s"]
    x = np.linspace(*xlim, 601)
    y = np.linspace(max(0, ylim[0]), ylim[1], 351)
    xx, yy = np.meshgrid(x, y)
    ud, uq = voltage(xx, yy, wm, P["Rs_ohm"])
    valid = (xx**2 + yy**2 <= P["Imax_A"]**2) & (ud**2 + uq**2 <= UFW**2)
    if np.any(valid):
        ax.contourf(xx, yy, valid.astype(float), levels=[.5, 1.5],
                    colors=[COLORS["feasible"]], zorder=0)
    angle = np.linspace(0, np.pi, 3001)
    ax.plot(P["Imax_A"]*np.cos(angle), P["Imax_A"]*np.sin(angle),
            color=COLORS["circle"], lw=1.5)
    for boundary, key, style in zip(boundaries, ("ideal", "resistive"), ("--", "-")):
        visible = boundary.copy()
        visible[:, visible[1] < 0] = np.nan
        ax.plot(visible[0], visible[1], color=COLORS[key], ls=style, lw=1.7)
    ax.axhline(case["Iq_projection_R0_A"], color=COLORS["projection"], ls="-.", lw=1.1)
    ax.axhline(0, color=".55", lw=.8)
    for key, color in (("R0", COLORS["ideal"]), ("Rs", COLORS["resistive"])):
        vertex = case[key]["top_vertex_A"]
        ax.plot(*vertex, "o", ms=4, color=color, markerfacecolor="white", zorder=5)
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("Id, А")
    ax.set_ylabel("Iq, А")
    ax.grid(alpha=.20)


def label(ax, text, point, location, color, fontsize=9):
    ax.annotate(text, xy=point, xytext=location, color=color, fontsize=fontsize,
                bbox={"facecolor": "white", "edgecolor": "none", "alpha": .92, "pad": 2},
                arrowprops={"arrowstyle": "->", "color": color, "lw": .8}, zorder=8)


def make_figure(cases, boundaries, path):
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})
    fig, axes = plt.subplots(2, 2, figsize=(16, 10),
                             gridspec_kw={"height_ratios": [1, 1.15]})
    fig.suptitle("Граница Iq по напряжению: проекция и допустимые пары Id/Iq", y=.99, fontsize=16)
    fig.text(.5, .955,
             f"Номинальная машина • UFW = {UFW:.3f} В • Imax = 420 А • положительная полуплоскость Iq",
             ha="center", fontsize=10)
    legend_items = [Line2D([], [], color=COLORS["circle"], label="Токовый круг |I| = 420 А"),
                    Line2D([], [], color=COLORS["ideal"], ls="--", label="|U| = UFW, R = 0"),
                    Line2D([], [], color=COLORS["resistive"], label="|U| = UFW, R = 0,02 Ом"),
                    Line2D([], [], color=COLORS["projection"], ls="-.", label="Iq = UFW / (ωe Lq), проекция при R = 0"),
                    Patch(facecolor=COLORS["feasible"], label="Допустимая область с R = 0,02 Ом и токовым кругом")]
    fig.legend(handles=legend_items, loc="upper center", bbox_to_anchor=(.5, .935),
               ncol=3, frameon=False, fontsize=9)
    for column, case in enumerate(cases):
        field(axes[0, column], case, boundaries[case["wm_rad_s"]], (-650, 450), (-15, 450))
        axes[0, column].set_title(f"{'а' if column == 0 else 'б'}) ωm = {case['wm_rad_s']:g} рад/с; ωe = {case['we_rad_s']:g} рад/с\n"
                                  "Общий масштаб обеих верхних панелей", fontsize=10)
        axes[0, column].text(185, case["Iq_projection_R0_A"]+12,
                             f"Iq,proj = {case['Iq_projection_R0_A']:.3f} А",
                             color=COLORS["projection"], fontsize=9,
                             bbox={"facecolor": "white", "edgecolor": "none", "alpha": .9})
    c240, c832 = cases
    bad = c240["counterexample_Id0_IqProjection"]
    axes[0, 0].plot(bad["id_A"], bad["iq_A"], "x", ms=7, mew=1.8, color=COLORS["projection"])
    label(axes[0, 0], f"Id = 0; Iq = Iq,proj\n|U| = {bad['voltage_V']:.1f} В > UFW",
          (bad["id_A"], bad["iq_A"]), (20, 355), COLORS["projection"], fontsize=8.5)
    point = c832["point_IdMinus420_Iq0"]
    for ax in (axes[0, 1], axes[1, 1]):
        ax.plot(-420, 0, "X", color="#812531", ms=7, zorder=6, clip_on=False)
    axes[0, 1].annotate("A", xy=(-420, 0), xytext=(-455, 25), fontsize=10, color="#812531")
    field(axes[1, 0], c240, boundaries[240.], (-352, -278), (269, 312))
    axes[1, 0].set_title("в) 240 рад/с: увеличение верхней части\nРавный масштаб осей; масштаб отличается от верхнего ряда", fontsize=10)
    label(axes[1, 0], f"R = 0: Iq,max = {c240['R0']['top_vertex_A'][1]:.3f} А",
          c240["R0"]["top_vertex_A"], (-350, 307), COLORS["ideal"], fontsize=8.5)
    label(axes[1, 0], f"R = 0,02 Ом: Iq,max = {c240['Rs']['top_vertex_A'][1]:.3f} А\n"
          f"Id = {c240['Rs']['top_vertex_A'][0]:.3f} А; |I| = {c240['Rs']['top_vertex_current_magnitude_A']:.2f} А",
          c240["Rs"]["top_vertex_A"], (-350, 274), COLORS["resistive"], fontsize=8.5)
    field(axes[1, 1], c832, boundaries[832.], (-430, -225), (-8, 108))
    axes[1, 1].set_title("г) 832 рад/с: увеличение эллипсов и точки A\nРавный масштаб осей; масштаб отличается от остальных панелей", fontsize=10)
    label(axes[1, 1], f"R = 0: Iq,max = {c832['R0']['top_vertex_A'][1]:.3f} А",
          c832["R0"]["top_vertex_A"], (-318, 100), COLORS["ideal"], fontsize=8.5)
    label(axes[1, 1], f"R = 0,02 Ом: Iq,max = {c832['Rs']['top_vertex_A'][1]:.3f} А\n"
          f"Id = {c832['Rs']['top_vertex_A'][0]:.3f} А",
          c832["Rs"]["top_vertex_A"], (-314, 60), COLORS["resistive"], fontsize=8.5)
    label(axes[1, 1], f"A: Id = −420 А; Iq = 0\n|U| = {point['voltage_V']:.3f} В > UFW",
          (-420, 0), (-397, 10), "#812531", fontsize=8.5)
    fig.text(.5, .046,
             "Горизонтальная проекция ограничивает отдельную координату Iq; она не гарантирует допустимость пары Id/Iq.\n"
             "Сопротивление изменяет верхнюю границу. Верхняя вершина эллипса также может находиться вне токового круга.",
             ha="center", fontsize=10)
    fig.text(.5, .013,
             "Статический расчёт: Ud = R·Id − ωe·Lq·Iq, Uq = R·Iq + ωe·(Ψ + Ld·Id), di/dt = 0. "
             "Показан уровень UFW; это не расчёт замкнутого контура при насыщении Umax.",
             ha="center", fontsize=9)
    fig.subplots_adjust(left=.06, right=.985, top=.82, bottom=.13, hspace=.38, wspace=.20)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def audit_results(cases, path):
    if not path.exists():
        return {"file": str(path), "available": False}
    reference = json.loads(path.read_text())
    errors = []
    for case in cases:
        other = next(row for row in reference["cases"] if row["wm"] == case["wm_rad_s"])
        errors.extend([abs(case["Iq_projection_R0_A"]-other["ideal_qbound"]),
                       abs(case["Rs"]["top_vertex_A"][1]-other["max_q_fullRs"]),
                       abs(case["Rs"]["top_vertex_A"][0]-other["id_at_maxq"]),
                       abs(case["Rs"]["center_A"][0]-other["ellipse_center_id"]),
                       abs(case["Rs"]["center_A"][1]-other["ellipse_center_iq"])])
    error = float(max(errors))
    assert error < 1e-9, "Independent numerical audit does not match"
    return {"file": str(path), "available": True, "max_coordinate_difference_A": error}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path,
                        default=Path("docs/img/control_fixes/iq_voltage_limit_20261117/geometry.png"))
    parser.add_argument("--data", type=Path,
                        default=Path("docs/data/control_fixes/iq_voltage_limit_20261117/geometry.json"))
    parser.add_argument("--audit", type=Path,
                        default=Path("tmp/iq_limit_derivation_20261117/numeric_audit.json"))
    args = parser.parse_args()
    cases, boundaries = numerical_results()
    audit = audit_results(cases, args.audit)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.data.parent.mkdir(parents=True, exist_ok=True)
    make_figure(cases, boundaries, args.out)
    metadata = {"parameters": {**P, "UFW_V": float(UFW), "Ich_A": P["Psi_Wb"]/P["Ld_H"]},
                "formulas": {"we": "pole_pairs*wm", "Ud": "R*Id-we*Lq*Iq", "Uq": "R*Iq+we*(Psi+Ld*Id)",
                             "UFW": "mFW*VDC/sqrt(3)", "R0_projection": "UFW/(we*Lq)",
                             "ellipse": "i = -inv(A)*[0,we*Psi] + UFW*inv(A)*[cos(theta),sin(theta)]",
                             "A": "[[R,-we*Lq],[we*Ld,R]]",
                             "upper_vertex": "center + UFW*inv(A)*(row_q(inv(A))/norm(row_q(inv(A))))"},
                "cases": cases, "independent_audit": audit, "figure": str(args.out),
                "plot_method": {"top_panels": "Identical limits Id [-650,450] A, Iq [-15,450] A; equal axis units",
                                "lower_panels": "Separately labelled zooms; equal axis units in every panel",
                                "upper_half_plane": "Only ellipse/current-circle branches with Iq>=0 are plotted; small negative display margin shows zero-current-axis markers",
                                "shading": "Intersection of current circle and R=0.02 voltage ellipse, Iq>=0; grid only for shading",
                                "boundaries_and_numbers": "Analytical affine parametrisation; vertices evaluated analytically",
                                "scope": "Static di/dt=0 calculation using UFW; not a closed-loop simulation or an Umax saturation model"}}
    args.data.write_text(json.dumps(metadata, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps({"figure": str(args.out), "data": str(args.data),
                      "audit_max_difference_A": audit.get("max_coordinate_difference_A"),
                      "Iminus420_Iq0_U_at832_V": cases[1]["point_IdMinus420_Iq0"]["voltage_V"]}))


if __name__ == "__main__":
    main()
