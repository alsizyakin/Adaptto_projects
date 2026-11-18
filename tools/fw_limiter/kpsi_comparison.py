#!/usr/bin/env python3
"""Plot the controlled Kpsi=125/25 comparison from compact archived results."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np
from scipy.io import loadmat


def read(root, name):
    folder = root / name
    config = json.loads((folder / 'configuration.json').read_text())
    summary = json.loads((folder / 'summary.json').read_text())
    curves = loadmat(folder / 'curves.mat', simplify_cells=True)
    assert summary['completed'] and summary['finite']
    assert float(config['qVoltageGain']) == 1
    return {'name': name, 'config': config, 'summary': summary,
            't': curves['t'], 'traces': curves['traces']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--old', type=Path, default=Path('docs/data/control_fixes/gain15_one_20261117'))
    parser.add_argument('--new', type=Path, default=Path('docs/data/control_fixes/gain15_one_kpsi25_20261117'))
    parser.add_argument('--out', type=Path, default=Path('docs/img/control_fixes/gain15_one_kpsi25_20261117'))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    pairs = [(read(args.old, 'gain1_saved'), read(args.new, 'gain1_k25_ffoff')),
             (read(args.old, 'gain1_other_ff'), read(args.new, 'gain1_k25_ffon'))]
    for old, new in pairs:
        a, b = dict(old['config']), dict(new['config'])
        assert float(a.pop('Kpsi')) == 125 and float(b.pop('Kpsi')) == 25
        assert a == b, 'More than Kpsi changed in this pair'

    def draw(ax, run, signal, window, color, style='-', factor=1, envelope=True):
        t, trace = run['t'], run['traces'][signal]
        mask = (t >= window[0]) & (t <= window[1])
        ax.plot(t[mask], np.asarray(trace['mean'])[mask]*factor,
                color=color, ls=style, lw=1.25)
        if envelope:
            ax.fill_between(t[mask], np.asarray(trace['min'])[mask]*factor,
                            np.asarray(trace['max'])[mask]*factor,
                            color=color, alpha=.12, linewidth=0)

    figures = []
    for name, window, title in [
        ('01_overview.png', (0, 2.2), 'Основные переходы'),
        ('02_decel.png', (1.98, 2.115), 'Сброс скорости'),
        ('03_acceleration.png', (1.495, 1.60), 'Быстрый разгон 240 → 832 рад/с')]:
        fig, axes = plt.subplots(5, 2, figsize=(15, 15), sharex='col', sharey='row')
        colors = ('#ac3b32', '#1669ad')
        for col, (old, new) in enumerate(pairs):
            for run, color in zip((old, new), colors):
                draw(axes[0, col], run, 'Iabs_physical', window, color)
                draw(axes[0, col], run, 'Iref_abs', window, color, '--', envelope=False)
                draw(axes[1, col], run, 'Id_physical', window, color)
                draw(axes[1, col], run, 'Idref', window, color, '--', envelope=False)
                draw(axes[2, col], run, 'Iq_physical', window, color)
                draw(axes[2, col], run, 'Iqref', window, color, '--', envelope=False)
                draw(axes[3, col], run, 'Uabs', window, color)
                draw(axes[4, col], run, 'psi_cmd', window, color, factor=1000)
                if name != '03_acceleration.png':
                    peak = run['summary']['windows']['all']['atPeakCurrent']
                    axes[0, col].scatter(peak['time_s'], peak['Iabs_physical'],
                                         color=color, s=22, zorder=5)
            axes[0, col].axhline(420, color='.3', ls=':', lw=1)
            axes[0, col].set_title('FF выключен' if col == 0 else 'FF включён, множитель 1')
            if name != '03_acceleration.png':
                for i, (run, color) in enumerate(zip((old, new), colors)):
                    peak = run['summary']['nativePeakCurrent']
                    k = run['config']['Kpsi']
                    axes[0, col].text(.02, .93-i*.09, f'Kψ={k}: Iпик={peak:.2f} А',
                                      color=color, transform=axes[0, col].transAxes, fontsize=9)
            p = new['config']['workspace']
            u = p['mFW']*p['VDC']/np.sqrt(3)
            umax = p['mMaxCurrent']*p['VDC']/np.sqrt(3)
            axes[3, col].axhline(u, color='.25', ls=':', lw=1, label=f'UFW={u:.2f} В')
            axes[3, col].axhline(umax, color='#6a7935', ls=':', lw=1, label=f'Umax={umax:.2f} В')
            axes[3, col].legend(loc='lower right', fontsize=8)
            axes[4, col].axhline(-130.2, color='.35', ls=':', lw=1)
            for row, label in enumerate(['Модуль тока, А', 'Id, А', 'Iq, А', '|U|, В', 'Команда ослабления, мВб']):
                ax = axes[row, col]
                ax.set_ylabel(label)
                ax.set_xlim(*window)
                ax.grid(alpha=.25)
            axes[-1, col].set_xlabel('Время, с')
        fig.suptitle(f'Gain15 = 1: влияние Kψ. {title}', fontsize=16, y=.992)
        handles = [Line2D([], [], color=c, label=f'Kψ={k}', lw=2)
                   for c, k in zip(colors, (125, 25))]
        handles += [Line2D([], [], color='.4', ls='-', label='Фактический ток'),
                    Line2D([], [], color='.4', ls='--', label='Окончательное задание')]
        fig.legend(handles=handles, loc='upper center', bbox_to_anchor=(.5, .971),
                   ncol=4, frameon=False, fontsize=10)
        fig.text(.5, .012, 'Линии: средние по бинам 0,25 мс; полосы: исходные min–max. '
                 'Пики взяты из native summary.\nВ каждой паре изменён только Kψ; '
                 'профиль скорости, Gain15, фильтры и токовые ПИ одинаковы.',
                 ha='center', fontsize=9)
        fig.subplots_adjust(left=.08, right=.98, top=.925, bottom=.065,
                            hspace=.16, wspace=.23)
        fig.savefig(args.out/name, dpi=135)
        plt.close(fig)
        figures.append(name)
    print(json.dumps({'figures': figures, 'oneFactorConfigurationCheck': True}))


if __name__ == '__main__':
    main()
