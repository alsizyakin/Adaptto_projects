"""Illustrate FF/I handover on a normalized static plant, not on PMSM.

Independent ODE checks of closed-form responses. All gains are illustrative.
Usage: python3 tools/fw_limiter/ff_handover_analysis.py --out tmp/fw_dynamic_ff_20261116
"""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from scipy.integrate import solve_ivp


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    tau, ki, kp = 0.04, 25.0, 0.8
    t = np.linspace(0, 0.4, 4001)

    # Ideal plant y=u, unit step required command. No saturation or delay.
    def ode(time, state):
        x, b, xpi = state
        h = 1.0 - b
        ypi = (xpi + kp) / (1.0 + kp)
        return [ki * (1.0 - x - h), h / tau, ki * (1.0 - ypi)]

    sol = solve_ivp(ode, (t[0], t[-1]), [0.0, 0.0, 0.0],
                    t_eval=t, rtol=1e-10, atol=1e-12)
    assert sol.success
    x, b, xpi = sol.y
    h = 1.0 - b
    y = x + h
    y_expected = 1.0 - (t / tau) * np.exp(-t / tau)
    xpi_expected = 1.0 - np.exp(-ki * t / (1.0 + kp))
    ypi = (xpi + kp) / (1.0 + kp)
    p = kp * (1.0 - ypi)
    residuals = {
        'washout_response_max_abs': float(np.max(np.abs(y - y_expected))),
        'pi_integral_max_abs': float(np.max(np.abs(xpi - xpi_expected))),
    }
    assert max(residuals.values()) < 1e-8

    # Check that moving the low-pass state into trim changes only bookkeeping.
    # Includes a model error f=1.2 and matched initial conditions.
    f = 1.2
    def transfer_ode(time, state):
        xbase, bstate, xtransfer = state
        bdot = (f - bstate) / tau
        return [ki * (1.0 - xbase - f), bdot,
                ki * (1.0 - xtransfer - f + bstate) + bdot]
    check = solve_ivp(transfer_ode, (0, t[-1]), [0, 0, 0], t_eval=t,
                      rtol=1e-10, atol=1e-12)
    assert check.success
    xb, bt, xt = check.y
    equivalent_residual = float(np.max(np.abs((xb + f) - (xt + f - bt))))
    assert equivalent_residual < 1e-9

    # P=k(f-x) can remove integral control authority and leave nonzero DC P.
    wrong_blend = []
    for k in [0.2, 0.5, 0.8]:
        xeq = (1.0 - k * f) / (1.0 - k)
        peq = k * (f - xeq)
        assert abs(xeq + peq - 1.0) < 1e-12
        wrong_blend.append({'k': k, 'x_equilibrium': xeq,
                            'fast_branch_equilibrium': peq})
    result = {
        'scope': 'Normalized ideal static plant y=u, unit step; NOT Simulink or PMSM validation',
        'illustrative_parameters': {'tau_s': tau, 'Ki_per_s': ki, 'Kp': kp},
        'independent_ode_residuals': residuals,
        'washout_peak_error': float(np.max(1.0 - y)),
        'washout_peak_error_theory': float(1.0 / np.e),
        'washout_peak_time_s': float(t[np.argmax(1.0 - y)]),
        'tracking_transfer_equivalence_residual': equivalent_residual,
        'wrong_model_blend_f_1p2': wrong_blend,
        'new_simulink_runs': 0,
    }
    (args.out / 'analysis.json').write_text(json.dumps(result, indent=2) + '\n')
    np.savez_compressed(args.out / 'curves.npz', time_s=t, washout=h,
                        washout_integral=x, washout_output=y,
                        pi_p=p, pi_integral=xpi, pi_output=ypi,
                        base_ff_output=xb+f, transferred_output=xt+f-bt)
    plt.rcParams.update({'font.size': 10})
    fig, ax = plt.subplots(1, 3, figsize=(16, 4.8), constrained_layout=True)
    fig.suptitle('Передача вклада FF → I: нормированный идеальный объект, не прогон PMSM', fontsize=14)
    ax[0].plot(t*1000, h, label='FF после washout')
    ax[0].plot(t*1000, x, label='Интегратор')
    ax[0].plot(t*1000, y, lw=2, label='Сумма')
    ax[0].axhline(1, c='k', ls=':', label='Требуемое воздействие')
    ax[0].set_title('Washout + I: провал 36,8%\nτ = 40 мс, Ki = 1/τ; FF точный')
    ax[1].plot(t*1000, p, label='P по фактической ошибке')
    ax[1].plot(t*1000, xpi, label='Интегратор')
    ax[1].plot(t*1000, ypi, lw=2, label='Сумма')
    ax[1].axhline(1, c='k', ls=':')
    ax[1].set_title('P + I: P → 0, I → 1\nKp = 0,8; Ki = 25 с⁻¹')
    ax[2].plot(t*1000, xb+f, lw=3, label='Постоянный FF + I')
    ax[2].plot(t*1000, xt+f-bt, '--', lw=2, label='FF затухает, вклад перенесён в I')
    ax[2].axhline(1, c='k', ls=':')
    ax[2].set_title('Перенос состояния: тот же выход\nFF ошибочен на +20%')
    for a in ax:
        a.set_xlabel('Время после ступени, мс')
        a.set_ylabel('Нормированное воздействие')
        a.grid(alpha=0.3)
        a.legend(fontsize=8, loc='best')
    fig.savefig(args.out / 'handover.png', dpi=150)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
