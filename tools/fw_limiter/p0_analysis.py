"""Full-resolution P0 evidence, including paired C/E parameter modes."""
from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path
import sys
sys.dont_write_bytecode = True
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from scipy.io import loadmat
from f02_figures import read, held, episodes
from baseline_comparison import compact_tracking

EXTRA = ('Idreq', 'Iqreq', 'Id_beforeCurrentLimit', 'Iq_request', 'Uq_limit',
         'Ud_raw', 'Uq_raw', 'integrator_d', 'integrator_q', 'integrator_fw',
         'fw_psi_cmd', 'fw_inputs', 'fw_e_norm', 'Iq_curLim', 'Iq_voltLim_used',
         'lq_current_den', 'lq_speed_den', 'psi_speed_den', 'Lq_est_raw', 'Psi_est_raw', 'Vdc_filt')


def parameter_sources(mode):
    flags={'E':('E','E'),'C':('C','C'),'PsiE_LqC':('E','C'),'PsiC_LqE':('C','E')}
    assert mode in flags,mode
    return dict(zip(('Psi','Lq'),flags[mode]))


def events(t, mask):
    e = episodes(t, mask)
    return {'totalDuration': sum(x['duration'] for x in e),
            'longestDuration': max((x['duration'] for x in e), default=0),
            'count': len(e), 'over20ms': [x for x in e if x['duration'] > .02 or x['open']]}


def figure(t, d, p, a, out, start=0, end=25, suffix='overview'):
    w = (t >= start) & (t <= end)
    x = t[w]
    fig, axes = plt.subplots(6, 1, figsize=(13, 13), sharex=True, layout='constrained')
    curves = [
        [('speed', 'ωm', '-'), ('Iq_request', 'Исходный запрос q, А', '--')],
        [('Id', 'Id', '-'), ('Idref', 'Idref после lim1', '--')],
        [('Iq', 'Iq', '-'), ('Iqref', 'Iqref', '--')],
        [('imeas', '|I|', '-'), ('iref', '|Iref|', '--')],
        [('Ud', 'Ud', '-'), ('Uq', 'Uq', '-'), ('dlimit', '+Udlim', ':'),
         ('minus_dlimit', '−Udlim', ':'), ('Uq_limit', 'Uqlim', '--')],
        [('Psi_percent', 'Ψ используемая / истина', '-'), ('Lq_percent', 'Lq используемая / истина', '-')],
    ]
    labels = ['рад/с; А', 'Ток d, А', 'Ток q, А', 'Модуль тока, А', 'Напряжение, В', 'Параметр, %']
    for ax, lines, label in zip(axes, curves, labels):
        for key, legend, style in lines:
            ax.plot(x, d[key][w], style, label=legend, lw=.85)
        ax.set(ylabel=label, xlim=(start, end)); ax.grid(alpha=.25)
        ax.legend(fontsize=8, loc='best', ncol=2)
    axes[3].axhline(1.05*p['Is_max'], color='black', ls=':', lw=1)
    axes[5].axhline(100, color='black', ls=':', lw=1)
    axes[-1].set_xlabel('Время, с')
    fig.suptitle(f"P0 · {a['id']} · {suffix}\n"
                 f"Ld {p['deltaLd']:+.0%}, Lq {p['deltaLq']:+.0%}, Ψ {p['deltaPsi']:+.0%}; "
                 f"max |I| = {a['maxMeasuredCurrent']:.2f} А; предел проверки 441 А", fontsize=12)
    fig.savefig(out / f"{a['id']}_{suffix}.png", dpi=130, bbox_inches='tight', pad_inches=.1)
    plt.close(fig)


def assess(root, spec, out):
    tag = spec['id']; folder = root / tag
    s = json.loads((folder/'summary.json').read_text())[tag]
    mode=spec.get('parameterMode','E')
    sources=parameter_sources(mode)
    t, d = read(folder, tag, s, mode=='C', EXTRA)
    p = s['parameters']; ts = p['FocDiscrTime']
    for key in ('Psi', 'Lq'):
        expected=d[key+'_est'] if sources[key]=='E' else p[key]
        np.testing.assert_allclose(d[key+'_used'], expected, rtol=0, atol=1e-12)
        d[key+'_percent'] = 100*d[key+'_used']/(p[key]*(1+p['delta'+key]))
    d['Idref'], d['Iqref'] = d['Iref_dq'].T
    for key in ('d', 'q'):
        np.testing.assert_allclose(d['I'+key+'req'], d['I'+key+'ref'], rtol=0, atol=1e-9)
    expected_budget = np.sqrt(np.maximum(0, p['Is_max']**2 - d['Idref']**2))
    budget_residual = float(np.max(abs(expected_budget-d['Iq_curLim'])))
    assert budget_residual < 1e-8
    expected_q = np.clip(d['Iq_request'], -np.minimum(expected_budget, d['Iq_voltLim_used']),
                         np.minimum(expected_budget, d['Iq_voltLim_used']))
    assert np.max(abs(expected_q-d['Iqref'])) < 1e-8
    # Ulim is logged at VectorBase/Gain, downstream of Gain1. It ALREADY
    # includes the d reserve; multiplying by dLimitGain again is incorrect.
    d['dlimit'] = d['Ulim']
    full_voltage_limit=p['mMaxCurrent']*d['Vdc_filt']/np.sqrt(3)
    np.testing.assert_allclose(d['dlimit'],s['controlStructure']['dLimitGain']*full_voltage_limit,atol=1e-9,rtol=0)
    expected_uq=np.sqrt(np.maximum(.001,full_voltage_limit**2-d['Ud']**2))
    np.testing.assert_allclose(d['Uq_limit'],expected_uq,atol=1e-7,rtol=0)
    d['minus_dlimit'] = -d['dlimit']
    err_d = abs(d['Id']-d['Idref']); err_q = abs(d['Iq']-d['Iqref'])
    changes = np.r_[True, (abs(np.diff(d['Iq_request'])) > 1e-6) | (abs(np.diff(d['speed'])) > 1e-6)]
    since = np.maximum.accumulate(np.where(changes, t, 0))
    settled = (t-since >= .05) & (t >= .05)
    peak = int(np.argmax(d['imeas']))
    expected_lower=np.maximum(-1.2*d['Psi_used'],-p['Ld']*p['Is_max'])
    lower_residual=float(np.max(abs(d['fw_inputs'][:,3]-expected_lower)))
    if spec.get('requireAgreedFluxLimit',False):
        assert lower_residual < 1e-10
    a = {k: s[k] for k in ('maxReferenceCurrent', 'maxMeasuredCurrent', 'referenceWithinLimit',
         'measuredWithinLimit', 'dutyWithinLimit', 'matSha256', 'sourceSha256', 'userSourceSha256',
         'completed', 'finite', 'coverage', 'fullResolution', 'signalCount', 'elapsed', 'finalTime',
         'referenceObservationResidual', 'fwVerification')}
    a.update(id=tag, scenario=spec, parameters=p, parameterMode=mode,parameterSources=sources,
             actualFwPeriod=s['controlStructure']['actualSampleTime'],
             peakTime=float(t[peak]), peakSpeed=float(d['speed'][peak]),
             maxMeasuredSpeed=float(np.max(abs(d['speed']))),
             dLimitDefinition='Logged VectorBase/Gain output; Gain1 reserve already included.',
             dLimitRange=[float(np.min(d['dlimit'])),float(np.max(d['dlimit']))],
             fullVoltageLimitRange=[float(np.min(full_voltage_limit)),float(np.max(full_voltage_limit))],
             fwVoltageTargetRange=[float(np.min(d['Vs_max'])),float(np.max(d['Vs_max']))],
             agreedFluxLowerBoundResidual=lower_residual,
             currentBudgetResidual=budget_residual,
             qLimiterResidual=float(np.max(abs(expected_q-d['Iqref']))),
             tracking_d=compact_tracking(s['tracking_d']), tracking_q=compact_tracking(s['tracking_q']),
             currentExcess=events(t, d['imeas']>1.05*p['Is_max']),
             dSaturationPositive=events(t, d['Ud']>=d['dlimit']-1e-6),
             dSaturationNegative=events(t, d['Ud']<=-d['dlimit']+1e-6),
             idFinalClamp=events(t, abs(d['Id_beforeCurrentLimit'])>p['Is_max']+1e-9),
             maxIdBeforeCurrentLimit=float(np.max(abs(d['Id_beforeCurrentLimit']))),
             fwProjectionBelowCurrentLimit=events(t, d['fw_inputs'][:,3] < -p['Is_max']*p['Ld']-1e-12),
             maxQErrorAfter50msSettled=float(np.max(err_q[settled])) if settled.any() else None,
             maxDErrorAfter50msSettled=float(np.max(err_d[settled])) if settled.any() else None,
             settledDuration=events(t,settled)['totalDuration'],
             parameterModeVerified=True, selectedEstimatesMatchOutputs=mode=='E', parameterRanges={},
             estimatorOutputRanges={},
             regressionPass=bool(s['referenceWithinLimit'] and s['measuredWithinLimit'] and s['dutyWithinLimit']
                                 and not s['tracking_d']['prolongedCount'] and not s['tracking_q']['prolongedCount']))
    # Native timestamps prove synchronous current denominator, without plot resampling.
    native = loadmat(folder/f'aug_{tag}.mat', simplify_cells=True,
                     variable_names=['Iq','lq_current_den','Lq_est','Psi_est'])
    den = native['lq_current_den']; iq_at_den = held(native['Iq'], den['t'])
    expected_den = np.where(iq_at_den >= 0, np.maximum(abs(iq_at_den), .1), -np.maximum(abs(iq_at_den), .1))
    a['lqCurrentDenominatorResidual'] = float(np.max(abs(den['y']-expected_den)))
    assert a['lqCurrentDenominatorResidual'] < 1e-8
    a['lqCurrentDenominatorPeriod'] = float(np.median(np.diff(den['t'])))
    for key in ('Psi','Lq'):
        v = d[key+'_used']
        a['parameterRanges'][key] = dict(min=float(v.min()), max=float(v.max()),
                                         truePlant=p[key]*(1+p['delta'+key]), initial=float(v[0]))
        a['estimatorOutputRanges'][key] = dict(min=float(np.min(d[key+'_est'])),
                                               max=float(np.max(d[key+'_est'])))
    chosen = sorted(set([float(t[peak]), float(t[np.argmax(err_q)]), 0., .005, 1., 8.5, 12.5, 24.5]))
    a['samples'] = []
    for time in chosen:
        k = int(np.argmin(abs(t-time)))
        a['samples'].append({'time': float(t[k]), **{n: float(d[n][k]) for n in
            ('speed','Id','Iq','Idref','Iqref','Iq_request','imeas','iref','Ud','Uq','Uq_limit',
             'Ud_raw','Uq_raw','integrator_d','integrator_q','integrator_fw','Psi_used','Lq_used')}})
    figure(t,d,p,a,out)
    focus_end = t[peak]+.5
    for name in ('dSaturationPositive','dSaturationNegative'):
        for event in a[name]['over20ms']:
            if event['start'] <= t[peak] <= event['end']:
                focus_end = max(focus_end,event['end']+.2)
    figure(t,d,p,a,out,max(0,t[peak]-.08),min(25,focus_end),'peak')
    (out/(tag+'.json')).write_text(json.dumps(a,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    print(tag, 'Ipeak', a['maxMeasuredCurrent'], 'reference', a['maxReferenceCurrent'],
          'pass', a['regressionPass'], 'd/q prolonged', s['tracking_d']['prolongedCount'],s['tracking_q']['prolongedCount'], flush=True)
    return a


def main():
    ap=ArgumentParser();ap.add_argument('runs',type=Path);ap.add_argument('output',type=Path);args=ap.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    specs=json.loads((args.runs/'cases.json').read_text())
    results=[assess(args.runs,s,args.output) for s in specs]
    summary={'cases':results,'sourceManifest':json.loads((args.runs/'source_manifest.json').read_text()),
             'toolSha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
             'criteria':'Diagnostic: actual current <= 1.05 Imax; reference <= Imax; no dq error >100 A lasting >20 ms; duties 0.005..0.995. Not a hardware release specification.',
             'settledDefinition':'External q request and imposed speed unchanged for 50 ms, sample tolerance 1e-6.'}
    (args.output/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2,allow_nan=False)+'\n')


if __name__=='__main__':main()
