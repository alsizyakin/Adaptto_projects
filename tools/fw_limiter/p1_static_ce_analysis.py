"""Matched C/E comparisons on the nominal P1 plateaus, using complete logs.

Existing C simulations and their archived analysis are reused; no C model is
resimulated or overwritten. Each pair must differ only in parameter selectors.
"""
from argparse import ArgumentParser
from pathlib import Path
import hashlib
import json

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

from p0_analysis import events
from p0_ce_analysis import load_case
from p1_static_analysis import PLATEAUS, write


def fingerprint():
    h = hashlib.sha256()
    for name in ('p1_static_ce_analysis.py', 'p1_static_analysis.py',
                 'p0_analysis.py', 'p0_ce_analysis.py', 'f02_figures.py',
                 'baseline_comparison.py'):
        h.update(Path(__file__).with_name(name).read_bytes())
    return h.hexdigest()


def derive(d, p):
    d['FF_A'] = d['Psi_d_ff']/p['Ld']
    d['trim_A'] = d['Psi_trim']/p['Ld']
    d['abs_de'] = abs(d['de'])
    d['abs_qe'] = abs(d['qe'])
    for key in ('Lq', 'Psi'):
        d[key+'_est_pct'] = 100*d[key+'_est']/p[key]
        d[key+'_used_pct'] = 100*d[key+'_used']/p[key]


def series(d, t, start, end, keys):
    w = (t >= start) & (t < end)
    return {k: {'min': float(d[k][w].min()), 'max': float(d[k][w].max()),
                'mean': float(d[k][w].mean()), 'peakToPeak': float(np.ptp(d[k][w]))}
            for k in keys}


def comparison(c, e, ca, ea, cd, ed, tc, te, dc, de):
    assert c['parameterMode'] == 'C' and e['parameterMode'] == 'E'
    excluded = {'id', 'parameterMode'}
    assert {k:v for k,v in c.items() if k not in excluded} == {k:v for k,v in e.items() if k not in excluded}
    assert ca['parameters'] == ea['parameters']
    assert ca['userSourceSha256'] == ea['userSourceSha256']
    np.testing.assert_array_equal(tc, te)
    residual = {}
    for key, tolerance in (('Iq_request', 1e-7), ('speed', 1e-4)):
        residual[key] = float(np.max(abs(dc[key]-de[key])))
        np.testing.assert_allclose(dc[key], de[key], atol=tolerance, rtol=0)
    for key in ('Psi', 'Lq'):
        np.testing.assert_allclose(dc[key+'_used'], ca['parameters'][key], atol=1e-12, rtol=0)
        np.testing.assert_allclose(de[key+'_used'], de[key+'_est'], atol=1e-12, rtol=0)
    result = {'speed': e['speedValues'][-1], 'constantCase': c['id'], 'estimatedCase': e['id'],
              'sameScenarioSourceParametersAndGrid': True, 'inputResiduals': residual,
              'matHashes': {'C': ca['matSha256'], 'E': ea['matSha256']},
              'metrics': {}, 'plateauDifferences': [], 'transitions': [], 'zeroQ': {}}
    for mode, a, d, data in (('C', ca, cd, dc), ('E', ea, ed, de)):
        result['metrics'][mode] = {key:a[key] for key in
            ('maxMeasuredCurrent', 'maxReferenceCurrent', 'regressionPass',
             'tracking_d', 'tracking_q', 'dSaturationPositive', 'dSaturationNegative')}
        result['metrics'][mode].update({key:d[key] for key in
            ('maxTailDError', 'maxTailQError', 'maxDErrorDuringSpeedPlateau',
             'maxQErrorDuringSpeedPlateau', 'maxTailIdPeakToPeak', 'maxTailIqPeakToPeak',
             'qVoltageSaturation', 'qCommandClipping', 'qCommandClippingAfter50ms')})
        result['zeroQ'][mode] = series(data, te, 19.5, 20.,
            ('Id', 'Iq', 'Idref', 'Iqref', 'Lq_est', 'Psi_est', 'Lq_used', 'Psi_used',
             'FF_A', 'trim_A', 'Iq_voltLim_used', 'Vabs_f'))
        mask = (te >= 2.05) & (abs(data['Iq']) < 1.)
        result['metrics'][mode]['lqBelowHalfTrueOnSmallQ'] = events(te, mask & (data['Lq_est_pct'] < 50.))
    for pc, pe in zip(cd['plateaus'], ed['plateaus']):
        assert pc['start'] == pe['start'] and pc['endExclusive'] == pe['endExclusive']
        result['plateauDifferences'].append({'start': pe['start'], 'end': pe['endExclusive'],
            'qRequest': pe['qRequest'],
            'EminusC': {key: pe['tail'][key]['mean']-pc['tail'][key]['mean'] for key in
                       ('Id', 'Iq', 'FF_A', 'trim_A', 'Vabs_f', 'Lq_est', 'Psi_est')},
            'tailErrorE': {'d': pe['maxDErrorTail'], 'q': pe['maxQErrorTail']},
            'recoveryEAfterRamp1A': pe['trackingRecovery1AAfterRamp'],
            'recoveryEAfterRampHalfVolt': pe['fwRecoveryHalfVoltAfterRamp']})
    for start, ramp_end in ((4,4.05), (6,6.05), (8,8.1), (10,10.05),
                            (12,12.05), (14,14.1), (16,16.1), (20,20.1)):
        end = ramp_end+.5
        w = (te >= start-.05) & (te < end)
        record = {'start': start, 'rampEnd': ramp_end, 'windowEnd': end, 'C': {}, 'E': {}}
        for mode, data in (('C', dc), ('E', de)):
            record[mode] = series(data, te, start-.05, end,
                ('Id', 'Iq', 'Idref', 'Iqref', 'abs_de', 'abs_qe', 'Lq_est_pct',
                 'Psi_est_pct', 'FF_A', 'trim_A', 'Iq_voltLim_used', 'Ud', 'Uq', 'Vabs_f'))
            j = np.flatnonzero(w)[np.argmax(np.maximum(data['abs_de'][w], data['abs_qe'][w]))]
            record[mode]['worstTrackingSample'] = {'time': float(te[j]), **{key:float(data[key][j]) for key in
                ('Id', 'Iq', 'Idref', 'Iqref', 'de', 'qe', 'Lq_est', 'Psi_est',
                 'FF_A', 'trim_A', 'Iq_voltLim_used', 'Ud', 'Uq', 'Vabs_f')}}
        result['transitions'].append(record)
    return result


def draw(records, out, name, start, end, rows, title, subset=None):
    selected = records if subset is None else [records[i] for i in subset]
    fig, axes = plt.subplots(len(rows), len(selected), figsize=(5.3*len(selected), 2.1*len(rows)),
                             squeeze=False, sharex='col', sharey='row', layout='constrained')
    for col, (spec, t, dc, de) in enumerate(selected):
        w = (t >= start) & (t <= end)
        for row, (ylabel, curves, level) in enumerate(rows):
            ax = axes[row,col]
            for mode, key, label, style in curves:
                data = dc if mode == 'C' else de
                ax.plot(t[w], data[key][w], style, lw=.85, label=label)
            if level is not None:
                ax.axhline(level, color='k', ls=':', lw=.7)
            ax.set_xlim(start, end)
            ax.grid(alpha=.25)
            ax.legend(fontsize=8, ncol=2, loc='best')
            if col == 0: ax.set_ylabel(ylabel)
        axes[0,col].set_title(f"{spec['speedValues'][-1]:.1f} рад/с", fontsize=12)
        axes[-1,col].set_xlabel('Время, с')
    fig.suptitle(title+'\nC — постоянные Ψ/Lq; E — обе оценки; номинальная машина, один сценарий', fontsize=14)
    fig.savefig(out/name, dpi=135, bbox_inches='tight', pad_inches=.12)
    plt.close(fig)


def pair(key):
    return (('C',key,'C','-'),('E',key,'E','-'))


def figures(records, out):
    rows = [('Id, А', pair('Id'), None),
            ('Iq, А', pair('Iq')+(('E','Iq_request','Запрос q','--'),), None),
            ('|Id − Idref|, А', pair('abs_de'), None),
            ('|Iq − Iqref|, А', pair('abs_qe'), None),
            ('Модуль U, В', pair('Vabs_f')+(('E','Vs_max','Цель ОП','--'),), None),
            ('Lq, % истины', (('C','Lq_est_pct','C: только наблюдение','--'),
                              ('E','Lq_est_pct','E: используется','-')), 100)]
    draw(records, out, 'ce_static_overview.png', 0, 25, rows, 'P1 · сравнение C/E на четырёх полках')
    zero_rows = [('Id, А', pair('Id'), None),
                 ('Iq, А', pair('Iq')+(('E','Iq_request','Запрос q','--'),), None),
                 ('Lq, % истины', (('C','Lq_est_pct','C: наблюдение','--'),
                                   ('E','Lq_est_pct','E: используется','-')), 100),
                 ('FF / Ld, А', pair('FF_A'), None),
                 ('Подстройка / Ld, А', pair('trim_A'), None),
                 ('Напряженческий лимит q, А', pair('Iq_voltLim_used'), None)]
    draw(records, out, 'ce_static_zero_return.png', 15.8, 22, zero_rows,
         'P1 · нулевой q, состояние оценок и возврат нагрузки', subset=(2,3))
    draw(records, out, 'ce_static_reversal.png', 7.95, 8.45, rows,
         'P1 · смена q: +42 → −42 А за 100 мс')
    return_rows = [rows[1], rows[2], rows[5], rows[4]]
    draw(records, out, 'ce_static_return_zoom.png', 19.995, 20.15, return_rows,
         'P1 · возврат q: 0 → +42 А после выдержки, увеличенный фрагмент')
    estimate_rows = [('Ψ, % истины', (('C','Psi_est_pct','C: наблюдение','--'),
                                     ('E','Psi_est_pct','E: используется','-')), 100),
                     ('Lq, % истины', (('C','Lq_est_pct','C: наблюдение','--'),
                                       ('E','Lq_est_pct','E: используется','-')), 100),
                     ('Напряженческий лимит q, А', pair('Iq_voltLim_used'), None)]
    draw(records, out, 'ce_static_estimates.png', 2.05, 25, estimate_rows,
         'P1 · оценки и расчётный q-бюджет после установления скорости')


def main():
    ap = ArgumentParser()
    ap.add_argument('constant_runs', type=Path)
    ap.add_argument('estimated_runs', type=Path)
    ap.add_argument('output', type=Path)
    args = ap.parse_args(); args.output.mkdir(parents=True, exist_ok=True)
    cr, er = args.constant_runs, args.estimated_runs
    cspecs = json.loads((cr/'cases.json').read_text())
    especs = json.loads((er/'cases.json').read_text())
    ca = json.loads((cr/'analysis/summary.json').read_text())
    ea = json.loads((er/'analysis/summary.json').read_text())
    assert len(cspecs) == len(especs) == 4
    records = []; comparisons = []
    for c,e,ac,ae,cd,ed in zip(cspecs,especs,ca['cases'],ea['cases'],ca['details'],ea['details']):
        assert c['id'] == ac['id'] == cd['id'] and e['id'] == ae['id'] == ed['id']
        sc,tc,dc = load_case(cr,c);se,te,de = load_case(er,e)
        derive(dc,sc['parameters']);derive(de,se['parameters'])
        result = comparison(c,e,ac,ae,cd,ed,tc,te,dc,de)
        comparisons.append(result);records.append((e,te,dc,de))
        write(args.output/(e['id']+'_comparison.json'), result)
    figures(records,args.output)
    write(args.output/'comparison_summary.json', {'comparisons':comparisons,
          'constantSummary':str(cr/'analysis/summary.json'),
          'estimatedSummary':str(er/'analysis/summary.json'),
          'analysisFingerprint':fingerprint(), 'scope':__doc__})
    for c in comparisons:
        print(c['speed'], 'E/C peak', c['metrics']['E']['maxMeasuredCurrent'], c['metrics']['C']['maxMeasuredCurrent'],
              'E tail d/q', c['metrics']['E']['maxTailDError'], c['metrics']['E']['maxTailQError'], flush=True)


if __name__ == '__main__':
    main()
