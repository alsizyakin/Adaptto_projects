"""Replay signed-request feedback on each recorded closed-loop trajectory."""
import json
from pathlib import Path

import numpy as np
from scipy.io import loadmat
from scipy.signal import lfilter

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[3] / 'tmp' / 'qs_switch4_20261119'


def evaluate(case):
    cfg = json.loads((WORK / case / 'config.json').read_text())
    d = loadmat(WORK / case / 'raw_work.mat', simplify_cells=True)['data']
    t = d['ref']['t']

    def signal(name):
        ts = d[name]
        time = np.atleast_1d(ts['t'])
        value = np.atleast_1d(ts['y'])
        if np.array_equal(time, t):
            return value
        return value[np.maximum(time.searchsorted(t,side='right')-1,0)]

    applied = signal('uq')
    request = signal('rawq') + signal('qcomp')
    bound = signal('uqlim')
    r = signal('radial')
    actual_error = signal('eu_raw')
    actual_filtered = signal('eu')
    fw = signal('ufw')
    cmd = signal('cmd')
    cmd_min = signal('psimin')
    assert np.max(abs(signal('ff'))) < 1e-12
    assert np.max(abs(np.clip(request,-bound,bound)-applied)) < 1e-8
    assert np.max(abs(signal('max3')-bound)) < 1e-8
    e_old = np.maximum(r, -applied)
    e_bound = np.maximum(r, -bound)
    e_proposed = np.maximum(r, -np.maximum(request,applied))
    assert np.max(abs((e_old if case=='sw1' else e_bound)-actual_error)) < 1e-8

    def filtered(x):
        return lfilter([0.0,0.1],[1.0,-0.9],x,zi=[actual_filtered[0]])[0]

    assert np.max(abs(filtered(actual_error)-actual_filtered))<1e-8
    step = cfg['FocDiscrTime']
    def projected_next(filt):
        return np.clip(cmd + cfg['Kpsi']*step*np.clip(filt/fw,-1,1), cmd_min, 0.)
    current_next = projected_next(actual_filtered)
    # Compare a one-tick update at the recorded state; do not propagate a changed state.
    probe_step_difference_A = (projected_next(filtered(e_proposed)) - current_next)/cfg['Ld']
    result = {}
    for k, low, high in [('all',0.,4.),('deceleration',2.1,3.)]:
        mask = (t>=low) & (t<high)
        req_minus_applied = request-applied
        differs = abs(e_proposed-actual_error)>0.01
        demand_clipped_above = req_minus_applied>0.01
        demand_clipped_below = req_minus_applied<-.01
        result[k] = {
            'max_abs_new_max3_minus_bound_V':float(np.max(abs((signal('max3')-bound)[mask]))),
            'max_abs_applied_minus_clipped_request_V':float(np.max(abs((np.clip(request,-bound,bound)-applied)[mask]))),
            'duration_positive_q_clipping_ms':float(1000*step*np.sum(mask&demand_clipped_above)),
            'duration_negative_q_clipping_ms':float(1000*step*np.sum(mask&demand_clipped_below)),
            'duration_proposed_raw_error_differs_from_selected_by_10mV_ms':float(1000*step*np.sum(mask&differs)),
            'max_abs_difference_proposed_vs_selected_error_V':float(np.max(abs((e_proposed-actual_error)[mask]))),
            'max_abs_projected_one_tick_difference_equiv_d_A':float(np.max(abs(probe_step_difference_A[mask]))),
        }
    return result


if __name__=='__main__':
    results = {k:evaluate(k) for k in ['sw1','sw0']}
    (HERE/'independent_feedback.json').write_text(json.dumps(results,indent=2)+'\n')
