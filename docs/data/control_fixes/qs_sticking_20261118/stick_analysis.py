"""Токовые задания, физический момент и ограничение напряжения в F06."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.io import loadmat

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
WORK = ROOT / "tmp/qs_sticking_20261118/F06"
FIG = ROOT / "docs/img/control_fixes/qs_sticking_20261118"


def intervals(t, mask):
    """Непрерывные правополуоткрытые интервалы удерживаемого сигнала."""
    edge = np.flatnonzero(np.diff(np.r_[False, mask[:-1], False]))
    return [(float(t[i]), float(t[j])) for i, j in zip(edge[::2], edge[1::2])]


def duration(t, mask):
    return float(np.sum(np.diff(t)[mask[:-1]]))


def ranges(signal):
    return [float(signal.min()), float(signal.max())]


def extract():
    cfg = json.loads((WORK / 'config.json').read_text())
    data = loadmat(WORK / 'raw_work.mat', simplify_cells=True)['data']
    t = data['ref']['t']
    assert np.all(np.diff(t) > 0) and t[-1] == 4.0
    def foc(name):
        a = data[name]
        if np.array_equal(t, a['t']):
            return a['y']
        # Физическая скорость и момент непрерывны. Дискретная команда удерживается.
        if name in ('speed', 'torque'):
            return np.interp(t, a['t'], a['y'])
        if len(np.atleast_1d(a['t'])) == 1:
            return np.full_like(t, a['y'])
        return a['y'][np.maximum(np.searchsorted(a['t'], t, side='right')-1, 0)]
    g = {k: foc(k) for k in data if k not in ('abc', 'ref')}
    g['t'] = t
    g['dr'], g['qr'] = data['ref']['y'].T
    assert all(np.isfinite(s).all() for s in g.values())
    a = data['abc']
    amp = np.sqrt(2/3*np.sum(np.square(a['y']), axis=1))
    k = np.argmax(amp)
    native_peak = dict(I_A=float(amp[k]), t_s=float(a['t'][k]))
    d, q, dr, qr, w = (g[k] for k in ('id', 'iq', 'dr', 'qr', 'speed'))
    psi0 = cfg['Psi']*(1+cfg['deltaPsi'])
    ld = cfg['Ld']*(1+cfg['deltaLd'])
    lq = cfg['Lq']*(1+cfg['deltaLq'])
    rs = cfg['Rs']*(1+cfg['deltaRs'])
    p = cfg['PolePairs']
    omega = w*p
    umax = cfg['mMaxCurrent']*cfg['VDC']/np.sqrt(3)
    g['ed'] = d-dr
    g['eq'] = q-qr
    g['udraw'] = g['rawd']-g['dcomp']
    g['uqraw'] = g['rawq']+g['qcomp']
    g['mdq'] = 1.5*p*(psi0+(ld-lq)*d)*q
    g['mref'] = 1.5*p*(psi0+(ld-lq)*dr)*qr
    g['flux'] = psi0+ld*d
    # Стационарное решение двух уравнений машины с выданными Ud/Uq.
    det = rs*rs+omega*omega*ld*lq
    bq = g['uq']-omega*psi0
    g['d_at_u'] = (rs*g['ud']+omega*lq*bq)/det
    g['q_at_u'] = (-omega*ld*g['ud']+rs*bq)/det
    g['vsteady'] = np.hypot(rs*dr-omega*lq*qr, rs*qr+omega*(psi0+ld*dr))
    # Достижимость пары при неизменном q и любой разрешённой d-координате.
    a1 = rs
    b1 = -omega*lq*qr
    a2 = omega*ld
    b2 = rs*qr+omega*psi0
    d_opt = -(a1*b1+a2*b2)/(a1*a1+a2*a2)
    d_circle = np.sqrt(np.maximum(cfg['Is_max']**2-qr*qr, 0))
    d_opt = np.clip(d_opt, -d_circle, 0)
    g['vbest'] = np.hypot(a1*d_opt+b1, a2*d_opt+b2)
    # Независимая проверка наложения компенсаций в насыщенной схеме.
    check = {"limited_ud_reconstruction_max_V": float(np.max(np.abs(g['pidlimd']-g['dcomp']-g['ud']))),
             "limited_uq_reconstruction_max_V": float(np.max(np.abs(g['pidlimq']+g['qcomp']-g['uq'])))}
    return cfg, g, umax, native_peak, check


def measure(cfg, g, umax, peak, check):
    t = g['t']
    active = (t>=2.1)&(t<3)
    extended = (t>=1.98)&(t<3.3)
    end = (np.abs(g['ed'])<=8.4)&(np.abs(g['eq'])<=8.4)
    corner = (np.abs(np.abs(g['ud'])-umax)<0.01)&(np.abs(g['uq'])<0.1)
    signs = (g['mref']*g['torque']<0)&(np.abs(g['mref'])>1)&(np.abs(g['torque'])>1)
    masks = {'d_corner_positive': corner&(g['ud']>0), 'd_corner_negative': corner&(g['ud']<0),
             'err_d_or_q_gt_8p4A': ~end, 'err_d_gt_50A': np.abs(g['ed'])>50,
             'err_q_gt_50A': np.abs(g['eq'])>50, 'opposite_torque_sign_min1Nm':signs,
             'raw_pi_d_limited': np.abs(g['rawd']-g['pidlimd'])>.01,
             'raw_pi_q_limited': np.abs(g['rawq']-g['pidlimq'])>.01,
             'ref_pair_ss_inside':g['vsteady']<=umax, 'same_q_ss_feasible':g['vbest']<=umax}
    def metric(v):
        spans = intervals(t,extended&v)
        spans = [i for i in spans if i[1]-i[0]>=.001]
        return dict(seconds_in_2p1_to_3=duration(t, active&v),
                    intervals_gt1ms_in_1p98_to_3p3_s=sorted(spans,key=lambda j:j[1]-j[0],reverse=True)[:5])
    counters = {k:metric(v) for k,v in masks.items()}
    summaries = {}
    for k in ('ed','eq','torque','mref','ud','uq','udraw','uqraw','eu','enorm','vsteady','vbest','flux'):
        z = g[k][active]
        summaries[k] = dict(min_max=ranges(z), rms=float(np.sqrt(np.mean(z*z))))
    summaries['torque_error_Nm'] = {'min_max':ranges((g['torque']-g['mref'])[active]),
                                    'rms':float(np.sqrt(np.mean((g['torque']-g['mref'])[active]**2)))}
    steady = (t>=2.15)&(t<2.91)
    core = {'window_s':[2.15, 2.91], 'min_max':{k:ranges(g[k][steady]) for k in
            ('ud','uq','eu_raw','eu','radial','negq','intd','intq','dr','qr','id','iq')},
            'mean_Idref_rate_A_s':float(np.mean(np.diff(g['dr'][steady])/np.diff(t[steady]))),
            'Iq_minus_frozen_voltage_ss_rms_A':float(np.sqrt(np.mean((g['iq'][steady]-g['q_at_u'][steady])**2)))}
    snapshots = []
    times=[2.12728,2.12762,2.12777,2.12778,2.12790,2.12800,
           2.92099,2.92101,2.92110,2.92135,2.92163,2.92173,1.99,2.08,2.1,2.11,2.12,2.13,2.15,2.2,2.4,2.55,2.6,2.65,2.7,2.8,2.9,2.95,3.0,3.05,3.1]
    for tm in sorted(times):
        i = np.searchsorted(t,tm-1e-9)
        keys = ['t','speed','extq','dr','qr','id','iq','torque','mref','ud','uq','udraw','uqraw',
                'eu','enorm','radial','negq','x','vsteady','vbest','intd','intq','flux','d_at_u','q_at_u']
        snapshots.append({k:float(g[k][i]) for k in keys})
    return dict(config=cfg, description="SI. 2.1 <= t < 3.0; time on FOC grid. Phase current peak on native physical grid. Torque request from final dq references and true machine parameters. Signed dq error measured − final reference.", 
                physical_peak=peak, checks=check, core=core, periods=counters, active_window=summaries, samples=snapshots)


def archive(g):
    keys = ['dr','qr','id','iq','torque','mref','speed','extq','ud','uq','udraw','uqraw',
            'radial','negq','eu','enorm','vsteady','vbest','intd','intq','flux']
    t = g['t']
    window=(t>=1.98)&(t<3.22)
    n=20  # 0,2 мс при Ts=10 мкс
    count=int(window.sum()//n*n)
    sample=t[window][:count].reshape(-1,n)
    z={'t':sample.mean(axis=1)}
    for k in keys:
        bins=g[k][window][:count].reshape(-1,n)
        z[k]=np.vstack([bins.mean(axis=1),bins.min(axis=1),bins.max(axis=1)]).astype('float32')
    np.savez_compressed(HERE/'window.npz', **z)


def line(ax,z,k,label,color,style='-'):
    t=z['t']; mean,lo,hi=z[k]
    ax.fill_between(t,lo,hi,color=color,alpha=.11,linewidth=0)
    ax.plot(t,mean,lw=1.45,ls=style,color=color,label=label)


def draw(z, umax):
    FIG.mkdir(parents=True,exist_ok=True)
    blue, red, gray='#20518d','#bd4223','#5f6874'
    fig, axes=plt.subplots(4,1,figsize=(11,9),sharex=True,layout='constrained')
    for ax,axis in zip(axes[:2],('q','d')):
        line(ax,z,'i'+axis,'Обратная связь',blue)
        line(ax,z,axis+'r','Конечное задание',red,'--')
        ax.set_ylabel(f'Ток {axis}, А')
    line(axes[0],z,'extq','Внешний запрос',gray,':')
    line(axes[2],z,'torque','Датчик момента',blue)
    line(axes[2],z,'mref','По конечным заданиям d/q',red,'--')
    axes[2].set_ylabel('Момент, Н·м')
    line(axes[3],z,'speed','Механическая скорость',gray)
    axes[3].set_ylabel('Скорость, рад/с')
    for ax in axes:
        ax.axvspan(2.12778,2.92101,color='#877950',alpha=.07,linewidth=0)
        ax.grid(alpha=.23); ax.legend(loc='best',ncols=2,fontsize=9)
    axes[-1].set_xlabel('Время, с')
    fig.suptitle('F06. Слежение за токами и моментом при снижении скорости\n'
                 'Выделено удержание положительного предельного Ud, 2,12778–2,92101 с',fontsize=13)
    fig.savefig(FIG/'tracking.png',dpi=145)
    plt.close(fig)
    fig, axes=plt.subplots(4,1,figsize=(11,9),sharex=True,layout='constrained')
    for ax,axis in zip(axes[:2],('d','q')):
        line(ax,z,'u'+axis+'raw','Запрос до отсечки',red)
        line(ax,z,'u'+axis,'Команда после отсечки',blue)
        for lim in (-umax,umax):
            ax.axhline(lim,ls=':',lw=.8,color=gray)
        ax.set_ylabel(f'Напряжение {axis}, В')
    line(axes[2],z,'radial','Радиальная ошибка',gray)
    line(axes[2],z,'negq','−Uq',red)
    line(axes[2],z,'eu','Ошибка после фильтра',blue)
    axes[2].set_ylabel('Ошибка ОП, В')
    axes[2].set_ylim(-10,2.5)
    axes[2].set_yticks([-8,-6,-4,-2,0,2])
    axes[2].axhline(0,ls=':',lw=.7,color=gray)
    line(axes[3],z,'vsteady','Для конечной пары d/q',red)
    line(axes[3],z,'vbest','Минимум при том же q',blue)
    axes[3].axhline(umax,color=gray,ls='--',label='Предел вектора')
    axes[3].set_ylabel('Напряжение\nв статике, В')
    for ax in axes:
        ax.axvspan(2.12778,2.92101,color='#877950',alpha=.07,linewidth=0)
        ax.grid(alpha=.23); ax.legend(loc='best',ncols=3,fontsize=9)
    axes[-1].set_xlabel('Время, с')
    fig.suptitle('F06. Ограничение напряжения и коррекция ослабления поля\n'
                 'Выделено предельное +Ud. Для ошибки ОП показан диапазон от −10 до +2,5 В',fontsize=13)
    fig.savefig(FIG/'voltage.png',dpi=145)
    plt.close(fig)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plot-only',action='store_true')
    args=parser.parse_args()
    if not args.plot_only:
        cfg,g,umax,peak,checks=extract()
        stats=measure(cfg,g,umax,peak,checks)
        (HERE/'metrics.json').write_text(json.dumps(stats,indent=2,ensure_ascii=False)+'\n')
        archive(g)
    cfg=json.loads((HERE/'metrics.json').read_text())['config']
    with np.load(HERE/'window.npz') as samples:
        draw(samples,cfg['mMaxCurrent']*cfg['VDC']/np.sqrt(3))
