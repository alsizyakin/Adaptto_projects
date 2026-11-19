"""Compare final dq references with the saved scenario, its held-q control and F07."""
import json
from pathlib import Path

import numpy as np
from scipy.io import loadmat

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
CASES = {
    'F06_saved': 'qs_sticking_20261118/F06',
    'F06_hold_q_after_2s': 'qs_sticking_20261118/hold',
    'F06_half_q_slope_after_2s': 'qs_sticking_20261118/slow_q',
    'F07_saved_previous': 'qs_review_20261118/F07',
}


def read_case(label, directory):
    cfg = json.loads((directory / 'config.json').read_text())
    signal = loadmat(directory / 'raw_work.mat', simplify_cells=True)['data']
    t = signal['ref']['t']
    dr, qr = signal['ref']['y'].T
    d, q = (signal[k]['y'] for k in ('id', 'iq'))
    assert all(np.array_equal(signal[k]['t'], t) for k in ('id', 'iq', 'ud', 'uq'))
    assert t[-1] == 4
    pole_pairs = cfg['PolePairs']
    psi = cfg['Psi']*(1+cfg['deltaPsi'])
    ld = cfg['Ld']*(1+cfg['deltaLd'])
    lq = cfg['Lq']*(1+cfg['deltaLq'])
    torque = 1.5*pole_pairs * (psi+(ld-lq)*d)*q
    torque_ref = 1.5*pole_pairs * (psi+(ld-lq)*dr)*qr
    if label == 'F06_hold_q_after_2s':
        ext = signal['external_q']
        mask = ext['t'] >= 2
        assert np.allclose(ext['y'][mask], cfg['Is_max'])
    if label == 'F06_half_q_slope_after_2s':
        ext = signal['external_q']
        for time, expected in ((2.1,0), (2.3,-420), (2.4,-420), (2.6,0), (2.8,420)):
            assert abs(np.interp(time,ext['t'],ext['y'])-expected)<0.1
    return dict(t=t,d=d,q=q,dr=dr,qr=qr,torque_error=torque-torque_ref,
                torque=torque,torque_ref=torque_ref,uq=signal['uq']['y'],
                ud=signal['ud']['y'])


def metrics(x, start, stop):
    mask = (x['t'] >= start) & (x['t'] < stop)
    dt = np.diff(x['t'][mask])[0]
    errors = {'id_A':x['d']-x['dr'], 'iq_A':x['q']-x['qr'],
              'torque_Nm':x['torque_error']}
    result = {'rms': {name:float(np.sqrt(np.mean(e[mask]**2)))
                      for name,e in errors.items()},
              'max_abs':{name:float(np.max(abs(e[mask])))
                         for name,e in errors.items()}}
    wrong = (x['torque']*x['torque_ref'] < 0) & (abs(x['torque_ref']) >= 10)
    result['opposite_sign_time_s_when_abs_final_ref_ge_10Nm'] = float(dt*np.sum(wrong[mask]))
    for name in ('id_A', 'iq_A'):
        result['time_above_100_' + name + '_s'] = float(dt*np.sum(abs(errors[name][mask])>100))
    return result


def main():
    cases = {label:read_case(label, ROOT/'tmp'/name) for label,name in CASES.items()}
    a, b = cases['F06_saved'], cases['F06_hold_q_after_2s']
    assert np.array_equal(a['t'],b['t'])
    before = a['t']<2
    pre = {key:float(abs(a[key][before]-b[key][before]).max())
           for key in ('d','q','dr','qr','ud','uq')}
    out = {'definition':'FOC-grid errors vs final dq request. Torque from physical machine parameters and dq feedback, positive motor convention.',
           'max_abs_pre_2s_difference_saved_vs_held':pre, 'cases':{}}
    c = cases['F06_half_q_slope_after_2s']
    assert np.array_equal(a['t'],c['t'])
    out['max_abs_pre_2s_difference_saved_vs_slow'] = {
        key:float(abs(a[key][before]-c[key][before]).max()) for key in ('d','q','dr','qr','ud','uq')}
    j = int(np.searchsorted(a['t'], 2.0))
    out['final_q_ref_A_at_2s_saved_held_slow'] = [float(case['qr'][j]) for case in (a,b,c)]
    for label,x in cases.items():
        out['cases'][label] = {f'{lo:g}..{hi:g}s':metrics(x,lo,hi)
                               for lo,hi in [(1.9,2),(2.1,3),(2,3.1),(0.05,4)]}
    (HERE/'scenario_comparison.json').write_text(json.dumps(out,indent=2)+'\n')


if __name__=='__main__':
    main()
