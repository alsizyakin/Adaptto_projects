"""Select follow-up runs from matched 440 V trajectories in the diagnostic windows."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.io import loadmat

WORK = Path(__file__).resolve().parents[4] / 'tmp/qs_validation_20261119'

def signs(result):
    data = result['target']
    longest = max(data[k] for k in ('ed_longest_gt100_s', 'eq_longest_gt100_s'))
    steady = data['steady_error_longest_s']
    exceed = max(0., data['peak_I_A'] - 441.)
    level = 2 if longest > .020 or steady > 0 else (1 if exceed or longest > 0 else 0)
    return dict(level=level, longest_100_s=longest, steady_s=steady,
                i_peak=data['peak_I_A'], d_rms=data['ed_rms_A'], q_rms=data['eq_rms_A'])


def ranking(result, ref, results):
    a, b = signs(result), signs(ref)
    # When either run has a tracking loss, prioritize tests where presence/absence
    # changes with machine parameters. For equivalent classes, use the change in
    # the observable tracking error over the target interval (in amperes).
    magnitude = max(abs(a[k]-b[k]) for k in ('q_rms', 'd_rms'))
    begin = result['target']['begin_s']
    t, q = [], []
    for trace in (result,ref):
        raw = loadmat(results/(trace['id']+'.mat'), variable_names=['t','iqref'], squeeze_me=True)
        t.append(raw['t'])
        q.append(raw['iqref'])
    assert np.array_equal(t[0],t[1])
    at = t[0] >= begin
    change_q = float(np.sqrt(np.mean(np.square(q[0][at].astype(float)-q[1][at]))))
    level = max(a['level'],b['level'])
    # Where tracking is sound, a change of available torque-producing current is
    # more informative than tenths of an ampere of tracking-noise differences.
    score = (level, abs(a['level']-b['level']), magnitude if level else change_q,
             change_q if level else magnitude, abs(a['i_peak']-b['i_peak']))
    return dict(profile=result['profile'], id=result['id'], begin_s=result['target']['begin_s'],
                key=score, change_rms_tracking_A=magnitude, change_rms_iqref_A=change_q,
                whole_run_peak_A=result['peak_I_A'], whole_run_peak_s=result['peak_I_s'],
                nominal_whole_run_peak_A=ref['peak_I_A'], case=a, nominal=b)


def pick(metrics, rows, results):
    picks = {}
    for model in ('F06', 'F07'):
        tracking = []
        reverse = []
        faults = []
        for row in rows:
            if (row['model']!=model or row['estimates'] != [0,0] or row['vdc']!=440 or
                row['id'] not in metrics or row['reference'] not in metrics or
                not row['profile'].startswith(('T1_', 'T2_', 'T3_')) or row['fault']=='nom' or
                row['profile'] in ('T3_acc_neg_half','T3_acc_neg_hold')):
                continue
            current = ranking(metrics[row['id']],metrics[row['reference']], results)
            if row['fault']=='saved':
                tracking.append(current)
                if row['profile'].startswith('T2_'):
                    reverse.append(current)
            else:
                faults.append(current)
        tracking.sort(key=lambda v:v['key'], reverse=True)
        reverse.sort(key=lambda v:(v['key'][0],max(v['case']['q_rms'],v['case']['d_rms'],
                                                   v['nominal']['q_rms'],v['nominal']['d_rms'])),
                     reverse=True)
        # For the estimator comparison use the worst OBSERVED erroneous object,
        # even when a different error vector improves upon an already failing nominal drive.
        faults.sort(key=lambda v: (v['case']['level'],v['case']['longest_100_s'],
                                   v['case']['steady_s'], max(0.,v['case']['i_peak']-441.),
                                   max(v['case']['q_rms'],v['case']['d_rms'])), reverse=True)
        by_peak=sorted(faults,key=lambda v:v['whole_run_peak_A'],reverse=True)
        picks[model] = dict(rank_T1_T3=tracking, rank_T2=reverse, rank_T4=faults,
                            rank_T4_by_whole_run_current=by_peak)
    return picks


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('metrics',type=Path)
    ap.add_argument('manifest',type=Path)
    ap.add_argument('--results', type=Path, default=WORK/'results')
    ap.add_argument('--output',type=Path)
    args=ap.parse_args()
    picks=pick(json.loads(args.metrics.read_text()),json.loads(args.manifest.read_text()),args.results)
    if args.output:
        args.output.write_text(json.dumps(picks, indent=1)+'\n')
    for model,groups in picks.items():
        for label,rank in groups.items():
            if rank:
                print(model,label,len(rank))
            for r in rank[:3]:
                print(r['id'],f"t ≥ {r['begin_s']:.5f}",r['key'],r['case'],r['nominal'])


if __name__=='__main__':
    main()
