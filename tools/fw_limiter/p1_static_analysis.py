"""Full-resolution plateau diagnostics for the prepared P1 nominal C/E runs.

The 1 A tracking band and 0.5 V FW band are diagnostic measurements, not
release requirements. C observes estimators; E also uses their outputs.
"""
from argparse import ArgumentParser
from pathlib import Path
import hashlib
import json
import xml.etree.ElementTree as ET
import zipfile

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

from p0_analysis import assess, events
from p0_ce_analysis import load_case


PLATEAUS = ((2., 4., 42.), (4.05, 6., 63.), (6.05, 8., 42.),
            (8.1, 10., -42.), (10.05, 12., -63.), (12.05, 14., -42.),
            (14.1, 16., 42.), (16.1, 20., 0.), (20.1, 25., 42.))


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2,
                               allow_nan=False) + '\n')


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def fingerprint():
    h = hashlib.sha256()
    for name in ('p1_static_analysis.py', 'p0_analysis.py', 'p0_ce_analysis.py',
                 'f02_figures.py', 'baseline_comparison.py'):
        h.update(Path(__file__).with_name(name).read_bytes())
    return h.hexdigest()


def embedded_scripts(path):
    result = {}
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if not name.startswith('simulink/stateflow/') or not name.endswith('.xml'):
                continue
            tree = ET.fromstring(z.read(name))
            for node in tree.iter('P'):
                if node.attrib.get('Name') == 'script':
                    result[name] = node.text or ''
    return result


def stats(t, y):
    x = t - t.mean()
    return {'mean': float(y.mean()), 'min': float(y.min()),
            'max': float(y.max()), 'peakToPeak': float(np.ptp(y)),
            'driftPerSecond': float(np.dot(x, y-y.mean()) / np.dot(x, x))}


def last_recovery(t, error, start, end, band):
    """Time from command ramp end until the error stays in band to next change."""
    w = np.flatnonzero((t >= start-1e-10) & (t < end-1e-10))
    bad = w[np.abs(error[w]) > band]
    if not len(bad):
        return 0.
    k = bad[-1]+1
    if k > w[-1] or t[w[-1]]-t[k] < .2:
        return None
    return max(0., float(t[k]-start))


def detail(spec, s, t, d):
    p = s['parameters']
    mode = spec['parameterMode']
    assert mode in ('C', 'E')
    for key in ('Psi', 'Lq'):
        expected = p[key] if mode == 'C' else d[key+'_est']
        np.testing.assert_allclose(d[key+'_used'], expected, atol=1e-12, rtol=0)
    assert all(p['delta'+key] == 0 for key in ('Ld', 'Lq', 'Psi', 'Rs'))
    expected_speed = np.interp(t, spec['speedTime'], spec['speedValues'])
    expected_q = p['Is_max']*np.interp(t, spec['iqTime'], spec['iqFraction'])
    # Speed is measured after the physical interface; compare table identity
    # separately and require the measured final plateau to reach its target.
    saved_speed = s['speedProfile']
    np.testing.assert_allclose(saved_speed['time'], spec['speedTime'], atol=1e-12, rtol=0)
    np.testing.assert_allclose(saved_speed['speed'], spec['speedValues'], atol=1e-10, rtol=0)
    np.testing.assert_allclose(d['Iq_request'], expected_q, atol=1e-7, rtol=0)
    np.testing.assert_allclose(d['speed'][t >= 2.05], spec['speedValues'][-1], atol=1e-4, rtol=0)
    d['Vmag'] = np.hypot(d['Ud'], d['Uq'])
    d['Vraw'] = np.hypot(d['Ud_raw'], d['Uq_raw'])
    d['FF_A'] = d['Psi_d_ff']/p['Ld']
    d['trim_A'] = d['Psi_trim']/p['Ld']
    d['fwerr_V'] = d['Vabs_f']-d['Vs_max']
    d['net_d_flux'] = p['Psi']+p['Ld']*d['Id']
    we = p['PolePairs']*d['speed']
    ud = p['Rs']*d['Id']-we*p['Lq']*d['Iq']
    uq = p['Rs']*d['Iq']+we*d['net_d_flux']
    voltage = np.hypot(ud, uq)
    d['steadySensitivity'] = np.divide(p['Rs']*ud+we*p['Ld']*uq, voltage,
                                      out=np.zeros_like(voltage), where=voltage>1e-9)
    d['Psi_est_pct'] = 100*d['Psi_est']/p['Psi']
    d['Lq_est_pct'] = 100*d['Lq_est']/p['Lq']
    plateau_records = []
    for start, end, request in PLATEAUS:
        w = (t >= end-.5) & (t < end-1e-10)
        assert w.sum() >= 5900
        np.testing.assert_allclose(d['Iq_request'][w], request, atol=1e-7, rtol=0)
        weak = bool(np.mean(d['Idref'][w]) < -1.)
        omega = float(we[w].mean())
        target = float(d['Vs_max'][w].mean())
        # Upper quadratic root gives the branch with positive d|U|/dId.
        # If Id=0 already fits the FW target, no weakening is required.
        qa = p['Rs']**2+(omega*p['Ld'])**2
        qb = omega*p['Rs']*(p['Ld']-p['Lq'])*request+omega**2*p['Ld']*p['Psi']
        qc = (omega*p['Lq']*request)**2+(p['Rs']*request+omega*p['Psi'])**2-target**2
        if qc <= 0:
            expected_id = 0.
        else:
            assert qb**2-qa*qc > 0
            expected_id = float((-qb+np.sqrt(qb**2-qa*qc))/qa)
            recovered_voltage = np.hypot(p['Rs']*expected_id-omega*p['Lq']*request,
                                         p['Rs']*request+omega*(p['Psi']+p['Ld']*expected_id))
            np.testing.assert_allclose(recovered_voltage, target, atol=1e-9, rtol=0)
        rec = {'start': start, 'endExclusive': end, 'qRequest': request,
               'tailStart': end-.5, 'tailSamples': int(w.sum()),
               'fieldWeakeningActiveInTail': weak,
               'stationaryExpectedId': expected_id,
               'meanIdMinusStationaryExpected': float(d['Id'][w].mean()-expected_id),
               'maxDErrorTail': float(np.max(abs(d['de'][w]))),
               'maxQErrorTail': float(np.max(abs(d['qe'][w]))),
               'maxQRequestClippingTail': float(np.max(abs(d['Iqref'][w]-d['Iq_request'][w]))),
               'trackingRecovery1AAfterRamp': last_recovery(t, np.maximum(abs(d['de']), abs(d['qe'])), start, end, 1.),
               'fwRecoveryHalfVoltAfterRamp': last_recovery(t, d['fwerr_V'], start, end, .5) if weak else None,
               'tail': {key: stats(t[w], d[key][w]) for key in
                        ('Id', 'Iq', 'Idref', 'Iqref', 'Vabs_f', 'Vmag', 'fwerr_V',
                         'FF_A', 'trim_A', 'integrator_fw', 'net_d_flux',
                         'steadySensitivity', 'Psi_est', 'Lq_est')}}
        plateau_records.append(rec)
    active = t >= 2.05
    command_limit = abs(d['Iqref']-d['Iq_request']) > 1e-6
    command_limit_after50ms = np.zeros_like(t, dtype=bool)
    for start, end, _ in PLATEAUS:
        command_limit_after50ms |= (t >= start+.05) & (t < end-1e-10)
    qsat = abs(d['Uq']) >= d['Uq_limit']-1e-6
    output = {
        'id': spec['id'], 'speedTarget': spec['speedValues'][-1],
        'scenarioChecks': {'qProfileMaxResidual': float(np.max(abs(d['Iq_request']-expected_q))),
                           'speedTableMatches': True,
                           'speedMeasuredVsIdealTableMaxResidual': float(np.max(abs(d['speed']-expected_speed))),
                           'speedPlateauMaxResidual': float(np.max(abs(d['speed'][active]-spec['speedValues'][-1])))},
        'diagnosticTrackingBandA': 1., 'diagnosticFwBandV': .5,
        'plateauTailSeconds': .5, 'plateaus': plateau_records,
        'maxDErrorDuringSpeedPlateau': float(np.max(abs(d['de'][active]))),
        'maxQErrorDuringSpeedPlateau': float(np.max(abs(d['qe'][active]))),
        'maxTailDError': max(x['maxDErrorTail'] for x in plateau_records),
        'maxTailQError': max(x['maxQErrorTail'] for x in plateau_records),
        'maxTailIdPeakToPeak': max(x['tail']['Id']['peakToPeak'] for x in plateau_records),
        'maxTailIqPeakToPeak': max(x['tail']['Iq']['peakToPeak'] for x in plateau_records),
        'qVoltageSaturation': events(t, qsat),
        'qCommandClipping': events(t, command_limit),
        'qCommandClippingAfter50ms': events(t, command_limit & command_limit_after50ms),
        'negativeNetDFlux': events(t, d['net_d_flux'] < 0),
        'negativeSteadySensitivityAfterRamp': events(t, active & (d['steadySensitivity'] < 0)),
        'maxRequestedVoltage': float(d['Vraw'].max()),
        'maxAppliedVoltage': float(d['Vmag'].max()),
        'estimatorNote': ('Both estimators compute, but C uses exact nominal constants. These outputs do not affect this run.'
                          if mode == 'C' else 'Both estimator outputs are selected and affect control.')}
    return output


def plot_columns(records, out, name, rows, start, end, title, subset=None):
    selected = records if subset is None else [records[i] for i in subset]
    fig, axes = plt.subplots(len(rows), len(selected), figsize=(5.2*len(selected), 2.15*len(rows)),
                             sharex='col', sharey='row', squeeze=False, layout='constrained')
    for col, rec in enumerate(selected):
        spec, _, t, d = rec
        w = (t >= start) & (t <= end)
        for row, (label, curves) in enumerate(rows):
            ax = axes[row, col]
            for key, legend, style in curves:
                ax.plot(t[w], d[key][w], style, lw=.85, label=legend)
            ax.set_xlim(start, end)
            ax.grid(alpha=.25)
            ax.legend(fontsize=8, loc='best', ncol=2)
            if col == 0:
                ax.set_ylabel(label)
        axes[0, col].set_title(f"{spec['speedValues'][-1]:.1f} рад/с", fontsize=12)
        axes[-1, col].set_xlabel('Время, с')
    modes = {r[0]['parameterMode'] for r in selected}
    assert len(modes) == 1
    sources = 'постоянные Ψ/Lq' if modes == {'C'} else 'оценки Ψ/Lq'
    fig.suptitle(title+f'\nНоминальная машина; в управлении {sources}; FF включена', fontsize=14)
    fig.savefig(out/name, dpi=135, bbox_inches='tight', pad_inches=.12)
    plt.close(fig)


def figures(records, out):
    current_rows = [
        ('Ток d, А', (('Id', 'Id', '-'), ('Idref', 'Idref', '--'))),
        ('Ток q, А', (('Iq', 'Iq', '-'), ('Iqref', 'Iqref', '--'), ('Iq_request', 'Запрос q', ':'))),
        ('Ошибка тока, А', (('de', 'Id − Idref', '-'), ('qe', 'Iq − Iqref', '-'))),
        ('Модуль U, В', (('Vabs_f', '|U|, ОС ОП', '-'), ('Vs_max', 'Цель ОП', '--'))),
        ('Эквивалент Id, А', (('FF_A', 'FF / Ld', '-'), ('trim_A', 'Подстройка / Ld', '-')))]
    plot_columns(records, out, 'static_overview.png', current_rows, 0, 25,
                 'P1 · четыре профиля с полками')
    plot_columns(records, out, 'static_reversal.png', current_rows, 7.95, 8.45,
                 'P1 · смена запроса q: +42 → −42 А за 100 мс')
    mode = records[0][0]['parameterMode']
    estimate_label = 'Неиспользуемая оценка, %' if mode == 'C' else 'Используемая оценка, %'
    zero_rows = [current_rows[1], current_rows[0], current_rows[3], current_rows[4],
                (estimate_label, (('Psi_est_pct', 'Ψ est / истина', '-'),
                                             ('Lq_est_pct', 'Lq est / истина', '-')))]
    plot_columns(records, out, 'static_zero_return.png', zero_rows, 15.8, 22,
                 'P1 · нулевой q и возврат нагрузки', subset=(2,3))
    entry_rows = [('Скорость, рад/с', (('speed', 'ωm', '-'),)), current_rows[0], current_rows[1],
                  current_rows[3], current_rows[4]]
    plot_columns(records, out, 'static_fw_entry.png', entry_rows, 0, 3.5,
                 'P1 · разгон и вход в ослабление поля', subset=(2,3))


def main():
    ap = ArgumentParser()
    ap.add_argument('runs', type=Path)
    ap.add_argument('output', type=Path)
    args = ap.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    specs = json.loads((args.runs/'cases.json').read_text())
    source_scripts = embedded_scripts(args.runs/'source_model.slx')
    assert len(source_scripts) == 11
    analyses = []; details = []; records = []; checks = []; fp = fingerprint()
    for spec in specs:
        tag = spec['id']; folder = args.runs/tag
        s = json.loads((folder/'summary.json').read_text())[tag]
        cache = args.output/(tag+'.json')
        a = json.loads(cache.read_text()) if cache.exists() else {}
        if a.get('analysisFingerprint') != fp or a.get('matSha256') != s['matSha256']:
            a = assess(args.runs, spec, args.output)
            a['analysisFingerprint'] = fp
            write(cache, a)
        assert embedded_scripts(folder/'baseline_source.slx') == source_scripts
        assert embedded_scripts(folder/f'aug_{tag}.slx') == source_scripts
        checks.append({'case': tag, 'embeddedScriptsUnchanged': 11,
                       'parameterModeResidual': s['parameterModeResidual']})
        s, t, d = load_case(args.runs, spec)
        analyses.append(a)
        details.append(detail(spec, s, t, d))
        records.append((spec, s, t, d))
        write(args.output/(tag+'_plateaus.json'), details[-1])
    for r in records[1:]:
        np.testing.assert_array_equal(records[0][2], r[2])
        np.testing.assert_allclose(records[0][3]['Iq_request'], r[3]['Iq_request'], atol=1e-7, rtol=0)
    figures(records, args.output)
    write(args.output/'control_code_checks.json', checks)
    write(args.output/'summary.json', {'cases': analyses, 'details': details,
          'sourceManifest': json.loads((args.runs/'source_manifest.json').read_text()),
          'analysisFingerprint': fp,
          'scope': __doc__, 'sameQProfileAndCurrentTimeGrid': True})
    for a, d in zip(analyses, details):
        print(a['id'], 'peak', a['maxMeasuredCurrent'], 'pass', a['regressionPass'],
              'tail d/q', d['maxTailDError'], d['maxTailQError'],
              'max slew d/q', d['maxDErrorDuringSpeedPlateau'], d['maxQErrorDuringSpeedPlateau'],
              'd sat +/-', a['dSaturationPositive']['totalDuration'], a['dSaturationNegative']['totalDuration'], flush=True)


if __name__ == '__main__':
    main()
