"""Build paired physical-machine tests for the two saved Simulink drives."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
WORK = ROOT / 'tmp/qs_validation_20261119'
MODELS = ('F06', 'F07')
NOM = (0., 0., 0., 0.)
SAVED = (-.2, -.2, -.2, .3)
CC = (0, 0)
EE = (1, 1)
SINGLES = {}
for index, parameter in enumerate(('psi', 'ld', 'lq', 'rs')):
    for sign, value in [('m', -.2), ('p', .2)]:
        vector = list(NOM)
        vector[index] = value
        SINGLES[parameter + sign + '20'] = tuple(vector)
CASES = {'nom': NOM, 'saved': SAVED, **SINGLES,
         'ich_low': (-.2, .2, 0., 0.), 'ich_high': (.2, -.2, 0., 0.)}
SETS = {'cc': CC, 'ee': EE, 'ec': (1, 0), 'ce': (0, 1)}
T_SAVED = (0, .1, .15, .2, 1.15, 1.5, 1.6, 2., 3.9, 4.)
W_SAVED = (0, 0, 104, 104, 240, 240, 832, 832, 50, 50)
Q_SAVED = tuple((i+t,v) for i in range(4) for t,v in ((0,420),(.2,-420),(.5,-420),(.7,420))) + ((4.,420),)
PROFILES = {}
ROWS = {}


def profile(name, speed, current, stop, saved=False):
    for pairs in (speed, current):
        assert pairs[0][0] == 0 and abs(pairs[-1][0] - stop) < 1e-9, (name, pairs)
        assert all(b[0] > a[0] for a, b in zip(pairs, pairs[1:]))
    # Snap the end of the final hold to a FOC tick, leaving every transition intact.
    stop = round(stop*100000)/100000
    speed = [*speed[:-1], (stop, speed[-1][1])]
    current = [*current[:-1], (stop, current[-1][1])]
    PROFILES[name] = dict(speed_t=[p[0] for p in speed], speed_v=[p[1] for p in speed],
                          q_t=[p[0] for p in current], q_v=[p[1] for p in current],
                          stop=stop, saved=saved)


def add(name, model, fault='saved', mode='cc', vdc=440):
    # Canonical result keys allow adaptive waves to reuse existing controls.
    prefix = f'{name}_{model}_{mode}_{vdc}'
    for f in ('nom', fault):
        key = f'{prefix}_{f}'
        ROWS[key] = dict(id=key, profile=name, model=model, reference=f'{prefix}_nom',
                         fault=f, mode=mode, errors=CASES[f], estimates=SETS[mode], vdc=vdc,
                         **PROFILES[name])


def define():
    profile('T0_saved', list(zip(T_SAVED, W_SAVED)), Q_SAVED, 4., saved=True)
    speed0 = list(zip(T_SAVED[:5], W_SAVED[:5]))
    current0 = list(Q_SAVED[:5])+[(1.15,-210)]
    for rate in (0, 2100, 3150, 4200):
        t_end = round(1.15 + 210/rate, 10) if rate else 1.15
        stop = 1.65
        final = -420 if rate else -210
        q = current0 + ([(t_end, final)] if rate else []) + [(stop, final)]
        profile(f'T1_{rate}', speed0+[(stop,240)], q, stop)
    for duration in (1.9, .1):
        finish = round(2.+duration, 10)
        stop = finish + .25
        profile('T2_slow' if duration > 1 else 'T2_fast',
                list(zip(T_SAVED[:8], W_SAVED[:8]))+[(finish,50),(stop,50)],
                [(0,300),(stop,300)], stop)
    # Fresh initial state per speed. Every plateau, including zero torque, lasts 0.22 s.
    for w in (240, 304, 450):
        t = round(.1 + w/2080., 10)
        speed = [(0,0),(.1,0),(t,w)]
        q = [(0,0), (t+.22,0)]
        for demand in (210, -210, -420, 420, 0, -420, 0, 420):
            previous_t, previous_q = q[-1]
            end = round(previous_t+abs(demand-previous_q)/4200., 10)
            q.extend([(end,demand),(round(end+.22,10),demand)])
        stop = q[-1][0]
        profile(f'T3_w{w}', speed+[(stop,w)], q, stop)
    # Original acceleration until reaching the 450 rad/s screening boundary.
    t450=1.5+(450-240)/5920.
    for sign, q in [('pos',210),('neg',-210)]:
        stop = t450+.25
        profile(f'T3_acc_{sign}', list(zip(T_SAVED[:6],W_SAVED[:6]))+[(t450,450),(stop,450)],
                [(0,q),(stop,q)], stop)
    half_end = 1.5+(450-240)/2960.
    half_stop = half_end+.25
    for suffix, final in [('half',450),('hold',240)]:
        profile(f'T3_acc_neg_{suffix}',
                list(zip(T_SAVED[:6],W_SAVED[:6]))+[(half_end,final),(half_stop,final)],
                [(0,-210),(half_stop,-210)], half_stop)
    # High Ich requires a deliberately non-operational speed to hold the d limit at q=0.
    profile('T5_dstop', [(0,0),(.1,0),(.85,1550),(1.3,1550),(1.7,304),(2.05,304)],
            [(0,0),(2.05,0)], 2.05)
    profile('T5_dstop_slow', [(0,0),(.1,0),(1.45,400),(2.20,1550),(2.70,1550),(3.90,304),(4.25,304)],
            [(0,0),(4.25,0)], 4.25)
    # Mirror runs start with zero q. Include a load change only after the speed has settled.
    for sign, k in [('rev',-1),('fwd',1)]:
        profile(f'T6_{sign}', [(0,0),(.1,0),(.4,k*300),(1.4,k*300)],
                [(0,0),(.65,0),(.7,k*210),(.92,k*210),(1.02,-k*210),(1.24,-k*210),
                 (1.29,0),(1.4,0)], 1.4)


def base():
    for m in MODELS:
        for mode in ('ee','cc'):
            add('T0_saved',m,mode=mode)
        for p in ('T1_4200','T1_2100','T1_0','T2_fast','T2_slow','T3_w240','T3_w304','T3_w450',
                  'T3_acc_pos','T3_acc_neg'):
            add(p,m)
        # Repeatable T1 fast front at 440 and 550 V. At 440 V, reuse the T1 pair.
        add('T1_4200',m,vdc=550)
        add('T5_dstop',m,'ich_high')
        for p in ('T6_rev','T6_fwd'):
            add(p,m)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--output',type=Path,default=WORK/'manifest.json')
    ap.add_argument('--t4',action='append',metavar='MODEL:PROFILE',
                    help='single-parameter errors and two Ich combinations on selected trajectory')
    ap.add_argument('--est',action='append',metavar='MODEL:PROFILE:FAULT',
                    help='four estimator selections, with matched zero-error controls')
    ap.add_argument('--ee',action='append',metavar='MODEL:PROFILE',
                    help='add saved errors and nominal in E/E')
    ap.add_argument('--mid',action='store_true',help='add intermediate 3150 A/s for T1')
    ap.add_argument('--acc-controls',action='store_true',
                    help='keep generator prehistory and halve or remove the final acceleration')
    ap.add_argument('--slow-dstop',action='store_true',help='slower entry into the sustained d-current limit')
    args=ap.parse_args()
    define()
    base()
    for item in args.t4 or []:
        m,p=item.split(':')
        for f in (*SINGLES,'ich_low','ich_high'):
            add(p,m,f)
    for item in args.est or []:
        m,p,f=item.split(':')
        for mode in SETS:
            add(p,m,f,mode)
    for item in args.ee or []:
        m,p=item.split(':')
        add(p,m,mode='ee')
    if args.mid:
        for m in MODELS:
            add('T1_3150',m)
    if args.acc_controls:
        for m in MODELS:
            for profile_name in ('T3_acc_neg_half', 'T3_acc_neg_hold'):
                add(profile_name,m)
    if args.slow_dstop:
        for m in MODELS:
            add('T5_dstop_slow', m, 'ich_high')
    for row in ROWS.values():
        ref=ROWS[row['reference']]
        assert row['model'] in MODELS and ref['errors']==NOM
        assert all(row[k]==ref[k] for k in ('profile','model','estimates','vdc','saved','stop','speed_t','speed_v','q_t','q_v'))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    tmp=args.output.with_suffix('.pending')
    tmp.write_text(json.dumps(list(ROWS.values()),indent=1)+'\n')
    tmp.replace(args.output)
    print(f'{len(ROWS)} runs in {args.output}')


if __name__=='__main__':
    main()
