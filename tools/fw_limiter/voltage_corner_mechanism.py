#!/usr/bin/env python3
"""Static illustration of a feasible target and an unfavourable voltage corner.

This does not simulate a controller or modify a Simulink model.
Run from the project root: python3 tools/fw_limiter/voltage_corner_mechanism.py
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
import numpy as np


R, LD, LQ, PSI, PP, IMAX = .02, .00031, .000305, .1024, 11, 420.
UFW = .95 * 440 / np.sqrt(3)
UMAX = .99 * 440 / np.sqrt(3)
UDMAX = .98 * UMAX
WM = 500.
WE = PP * WM
TARGET = np.array([-IMAX, 0.])
A = np.array([[R, -WE * LQ], [WE * LD, R]])
BEMF = np.array([0., WE * PSI])
CORNER = np.array([-UDMAX, -np.sqrt(UMAX**2 - UDMAX**2)])
TARGET_U = A @ TARGET + BEMF
CORNER_I = np.linalg.solve(A, CORNER - BEMF)


def voltage(d, q, wm=WM):
    w = PP * wm
    return R * d - w * LQ * q, R * q + w * (PSI + LD * d)


def main():
    out = Path('docs/img/control_fixes/voltage_budget_mechanism_20261117')
    data = Path('docs/data/control_fixes/voltage_budget_mechanism_20261117')
    out.mkdir(parents=True, exist_ok=True)
    data.mkdir(parents=True, exist_ok=True)
    theta = np.linspace(0, 2 * np.pi, 4097)
    unit = np.array([np.cos(theta), np.sin(theta)])
    ellipse_max = np.linalg.solve(A, UMAX * unit - BEMF[:, None])
    ellipse_fw = np.linalg.solve(A, UFW * unit - BEMF[:, None])
    residual = float(np.max(np.abs(np.linalg.norm(A @ ellipse_max + BEMF[:, None], axis=0) - UMAX)))
    assert residual < 1e-9
    assert np.linalg.norm(TARGET_U) < UFW
    assert abs(TARGET_U[0]) < UDMAX
    assert np.linalg.norm(CORNER_I) < IMAX
    assert np.max(np.abs(A @ CORNER_I + BEMF - CORNER)) < 1e-9

    fig, axes = plt.subplots(1, 2, figsize=(15, 8.3))
    ax = axes[0]
    u = np.linspace(-270, 270, 801)
    xx, yy = np.meshgrid(u, u)
    valid = (xx**2 + yy**2 <= UMAX**2) & (np.abs(xx) <= UDMAX)
    ax.contourf(xx, yy, valid.astype(float), levels=[.5, 1.5], colors=['#e2efdf'], zorder=0)
    ax.plot(*(UMAX * unit), color='#3c454b', lw=1.7)
    ax.plot(*(UFW * unit), color='#477cba', lw=1.4, ls='--')
    for x in (-UDMAX, UDMAX):
        ax.axvline(x, color='#935e96', ls=':', lw=1.2)
    ax.plot([-UDMAX, -UDMAX], [CORNER[1], -CORNER[1]],
            color='#935e96', lw=4.0, alpha=.85, zorder=4)
    ax.scatter(*CORNER, marker='s', s=65, color='#bb463e', zorder=6)
    ax.scatter(*TARGET_U, marker='o', s=65, color='#1f7a5b', zorder=6)
    ax.annotate(f'B: удерживаемое напряжение\nUd = {CORNER[0]:.2f} В\nUq = {CORNER[1]:.2f} В',
                xy=CORNER, xytext=(-205, 105), fontsize=10, color='#9b332e',
                arrowprops={'arrowstyle': '-', 'color': '#bb463e'},
                bbox={'facecolor': 'white', 'edgecolor': 'none', 'alpha': .8})
    ax.annotate(f'A: напряжение для задания\nUd = {TARGET_U[0]:.2f} В\nUq = {TARGET_U[1]:.2f} В',
                xy=TARGET_U, xytext=(25, -110), fontsize=9.5, color='#1f6e53',
                arrowprops={'arrowstyle': '-', 'color': '#1f7a5b'},
                bbox={'facecolor': 'white', 'edgecolor': 'none', 'alpha': .85})
    ax.annotate('', xy=TARGET_U, xytext=CORNER,
                arrowprops={'arrowstyle': '->', 'color': '#60676d', 'linestyle': '--',
                            'linewidth': 1.25, 'connectionstyle': 'arc3,rad=.12'})
    ax.text(-244, 15, 'Оставшийся q-бюджет:\n±50,05 В', fontsize=9, color='#804780',
            ha='left', va='center')
    ax.set(xlabel='Ud, В', ylabel='Uq, В', xlim=(-275, 275), ylim=(-275, 275),
           title='Напряжения: точка A доступна\nпри другом распределении Ud/Uq')

    ax = axes[1]
    dd = np.linspace(-490, -150, 751)
    qq = np.linspace(-200, 200, 751)
    dx, qy = np.meshgrid(dd, qq)
    ud, uq = voltage(dx, qy)
    feasible = ((dx**2 + qy**2 <= IMAX**2) & (ud**2 + uq**2 <= UMAX**2)
                & (np.abs(ud) <= UDMAX))
    ax.contourf(dx, qy, feasible.astype(float), levels=[.5, 1.5], colors=['#e2efdf'], zorder=0)
    ax.plot(*ellipse_max, color='#3c454b', lw=1.7)
    ax.plot(*ellipse_fw, color='#477cba', lw=1.4, ls='--')
    ax.plot(*(IMAX * unit), color='#a37836', lw=1.5)
    # The d-voltage strip is oblique in the current plane. Show both boundaries
    # explicitly; the feasible-area mask above already includes this strip.
    for ud_bound in (-UDMAX, UDMAX):
        q_bound = (R * dd - ud_bound) / (WE * LQ)
        ax.plot(dd, q_bound, color='#935e96', ls=':', lw=1.2)
    ax.scatter(*CORNER_I, marker='s', s=65, color='#bb463e', zorder=6)
    ax.scatter(*TARGET, marker='o', s=65, color='#1f7a5b', zorder=6)
    ax.annotate(f'B: равновесие при зажатом Ud/Uq\nId = {CORNER_I[0]:.2f} А, Iq = {CORNER_I[1]:.2f} А\n|I| = {np.linalg.norm(CORNER_I):.2f} А',
                xy=CORNER_I, xytext=(-455, 165), fontsize=9, color='#9b332e',
                arrowprops={'arrowstyle': '-', 'color': '#bb463e'},
                bbox={'facecolor': 'white', 'edgecolor': 'none', 'alpha': .85})
    ax.annotate(f'A: задание Id = −420 А, Iq = 0\n|Uтреб| = {np.linalg.norm(TARGET_U):.2f} В',
                xy=TARGET, xytext=(-474, -90), fontsize=9.5, color='#1f6e53',
                arrowprops={'arrowstyle': '-', 'color': '#1f7a5b'},
                bbox={'facecolor': 'white', 'edgecolor': 'none', 'alpha': .85})
    ax.text(-320, -195, 'Обе точки находятся\nв допустимой области.\nТоки в них различаются.',
            fontsize=9.5, color='#3e4b44', ha='center')
    ax.set(xlabel='Id, А', ylabel='Iq, А', xlim=(-490, -150), ylim=(-200, 200),
           title='Токи: требуемая и удерживаемая\nстационарные рабочие точки')
    for ax in axes:
        ax.axhline(0, color='.6', lw=.7)
        ax.axvline(0, color='.6', lw=.7)
        ax.grid(alpha=.2)
        ax.set_aspect('equal', adjustable='box')

    fig.suptitle('Удержание на пределе напряжения при уже достижимом задании\n'
                 'Статическая иллюстрация для ωm = 500 рад/с; ωe = 5500 рад/с',
                 y=.99, fontsize=15)
    fig.legend(handles=[
        Line2D([], [], color='#3c454b', lw=1.7, label=f'|U| = Umax = {UMAX:.2f} В'),
        Line2D([], [], color='#477cba', lw=1.4, ls='--', label=f'|U| = UFW = {UFW:.2f} В'),
        Line2D([], [], color='#935e96', lw=1.2, ls=':', label=f'|Ud| ≤ {UDMAX:.2f} В'),
        Line2D([], [], color='#a37836', lw=1.5, label='Токовый круг 420 А'),
        Patch(facecolor='#e2efdf', edgecolor='none', label='Совместно допустимая область')],
        ncol=3, loc='upper center', bbox_to_anchor=(.5, .913), frameon=False, fontsize=9.5)

    fig.text(.5, .115,
             'Для того же задания (−420; 0): при 832 рад/с требуется 254,56 В > Umax; '
             f'при 500 рад/с — {np.linalg.norm(TARGET_U):.2f} В < Umax.\n'
             'В точке B оба токовых ПИ хотят уменьшить свою координату: '
             f'ошибки «задание − ток» равны {TARGET[0]-CORNER_I[0]:.2f} А и {TARGET[1]-CORNER_I[1]:.2f} А.',
             fontsize=10, ha='center', va='center')
    fig.text(.5, .032,
             'Это расчёт двух стационарных точек по уравнениям машины, не новый прогон и не результат текущей исправленной модели.\n'
             'Пунктирная стрелка сопоставляет два вектора и не показывает переходный процесс. '
             'Масштабы панелей различаются.',
             ha='center', va='center', fontsize=9)
    fig.subplots_adjust(left=.065, right=.98, top=.79, bottom=.20, wspace=.25)
    fig.savefig(out/'corner.png', dpi=160)
    plt.close(fig)

    critical = {}
    for name, limit in [('UFW', UFW), ('Umax', UMAX)]:
        critical[name] = float(np.sqrt(limit**2-(R*IMAX)**2)/(PP*abs(PSI-LD*IMAX)))
    cases = []
    for wm in (832., 500., 200.):
        uv = np.array(voltage(*TARGET, wm))
        cases.append({'wm_rad_s': wm, 'Ud_target_V': float(uv[0]), 'Uq_target_V': float(uv[1]),
                      'U_target_V': float(np.linalg.norm(uv)),
                      'target_feasible_Umax_and_dlimit': bool(np.linalg.norm(uv)<=UMAX and abs(uv[0])<=UDMAX),
                      'target_feasible_UFW': bool(np.linalg.norm(uv)<=UFW)})
    result = {
        'scope': 'Static algebraic illustration only. No simulation or model modification. Not a result for the updated RsId-budget model.',
        'parameters': {'R_ohm': R, 'Ld_H': LD, 'Lq_H': LQ, 'Psi_Wb': PSI, 'pole_pairs': PP,
                       'Imax_A': IMAX, 'UFW_V': float(UFW), 'Umax_V': float(UMAX), 'Udmax_V': float(UDMAX)},
        'wm_rad_s': WM, 'we_rad_s': WE,
        'target_current_A': TARGET.tolist(), 'target_voltage_V': TARGET_U.tolist(),
        'held_corner_voltage_V': CORNER.tolist(), 'held_corner_equilibrium_current_A': CORNER_I.tolist(),
        'held_corner_current_magnitude_A': float(np.linalg.norm(CORNER_I)),
        'errors_reference_minus_current_A': (TARGET-CORNER_I).tolist(),
        'ellipse_voltage_residual_max_V': residual,
        'critical_wm_for_target_rad_s': critical, 'speed_examples': cases,
        'arrow_meaning': 'Comparison of two static voltage vectors, not a simulated transient or guaranteed recovery trajectory.'}
    (data/'corner.json').write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps({'corner_current_A': CORNER_I.tolist(), 'target_voltage_V': TARGET_U.tolist(),
                      'critical_wm': critical, 'residual_V': residual}, ensure_ascii=False))


if __name__ == '__main__':
    main()
