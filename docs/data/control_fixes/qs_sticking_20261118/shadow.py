"""Offline replay of two alternative FW-error inputs on the recorded F06 trajectory."""
import json
from pathlib import Path

import numpy as np
from scipy.io import loadmat
from scipy.signal import lfilter


HERE = Path(__file__).resolve().parent
CASE = HERE.parents[3] / 'tmp/qs_sticking_20261118/F06'
WINDOWS = (
    ('before_clamp', 2.12000, 2.12778),
    ('entry', 2.12778, 2.15000),
    ('established', 2.15000, 2.91000),
)


def run():
    s = loadmat(CASE / 'raw_work.mat', simplify_cells=True)['data']
    cfg = json.loads((CASE / 'config.json').read_text())
    time = s['uq']['t']
    period = cfg['FocDiscrTime']
    assert np.allclose(np.diff(time), period, rtol=0, atol=2e-15)

    def align(name):
        t = s[name]['t']
        if np.array_equal(t, time):
            return s[name]['y']
        indices = np.searchsorted(t, time, side='right').clip(1, len(t)) - 1
        return s[name]['y'][indices]

    radial = align('radial')
    q_limited = align('uq')
    q_requested = align('rawq') + align('qcomp')
    recorded = align('eu_raw')
    actual_filtered = align('eu')
    u_fw = align('ufw')
    assert np.max(abs(q_limited - align('pidlimq') - align('qcomp'))) < 1e-9

    def filtered(raw):
        # The recorded filter has a one-tick input lag, T = 10 Ts.
        return lfilter([0.0, 0.1], [1.0, -0.9], raw, zi=[actual_filtered[0]])[0]

    curves = {
        'applied': np.maximum(radial, -q_limited),
        'requested': np.maximum(radial, -q_requested),
        'one_sided': np.maximum(radial, -np.maximum(q_requested, q_limited)),
    }
    raw_error = np.max(abs(curves['applied'] - recorded))
    filter_error = np.max(abs(filtered(curves['applied']) - actual_filtered))
    normalization_error = np.max(abs(np.clip(actual_filtered / u_fw, -1, 1) - align('enorm')))
    assert raw_error < 1e-9 and filter_error < 1e-9 and normalization_error < 1e-10
    assert np.all(radial <= curves['one_sided'] + 1e-11)
    assert np.all(curves['one_sided'] <= curves['applied'] + 1e-11)

    report = {
        'source_sha256': cfg['sourceSHA256'],
        'interpretation': 'Fixed recorded currents, PI commands, speed and applied voltages; no feedback to model. Rates are unconstrained equivalent Id-reference rates from Kpsi*e_norm/Ld_nom, before state projection/delays.',
        'formulas': {
            'applied': 'max(r,-Uq_limited)',
            'requested': 'max(r,-Uq_requested)',
            'one_sided': 'max(r,-max(Uq_requested,Uq_limited))',
            'filtered': 'e[k]=0.9*e[k-1]+0.1*e_raw[k-1]; e_norm=clip(e/Ufw,-1,1)',
        },
        'verification': {'max_recorded_raw_error_V': float(raw_error),
                         'max_recorded_filter_error_V': float(filter_error),
                         'max_recorded_normalization_error': float(normalization_error),
                         'radial_le_one_sided_le_applied_all_samples': True},
        'windows': {},
    }
    for name, start, end in WINDOWS:
        # All boundaries are exact FOC ticks. Half-open windows have integer counts.
        i = slice(round(start / period), round(end / period))
        qr = q_requested[i]
        stats = {
            't_s': [start, end], 'samples': len(qr),
            'requested_q_V': [float(qr.min()), float(qr.max())],
            'requested_q_sign_changes': int(np.count_nonzero(np.diff(qr >= 0))),
        }
        for method, raw in curves.items():
            eu = filtered(raw)[i]
            norm = np.clip(eu / u_fw[i], -1, 1)
            rate = cfg['Kpsi'] * norm / cfg['Ld']
            stats[method] = {
                'radial_selected_fraction': float(np.mean(np.abs(raw[i] - radial[i]) < 1e-8)),
                'filtered_V': [float(eu.min()), float(eu.max())],
                'positive_filtered_ms': float(np.sum(norm > 0) * period * 1000),
                'positive_clip_ms': float(np.sum(norm >= 1) * period * 1000),
                'rate_A_per_s': [float(rate.min()), float(rate.max())],
                'max_positive_increment_A_per_tick': float(max(0.0, rate.max()) * period),
            }
        report['windows'][name] = stats
    (HERE / 'shadow.json').write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')


if __name__ == '__main__':
    run()
