"""Сравнение позиций Manual Switch4 по исходным сеткам решателя и FOC."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from scipy.io import loadmat

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
WORK = ROOT/'tmp/qs_switch4_20261119'
FIG = ROOT/'docs/img/control_fixes/qs_switch4_20261119'
LABELS = {'sw1': 'Старая ветвь (1)', 'sw0': 'Новая ветвь (0)'}
WINDOWS = {'all': (0, 4), 'startup': (0, .05), 'after_start': (.05, 4),
           '2.1_to_3': (2.1, 3), 'rise': (1.5, 1.6), 'high': (1.6, 2),
           'decel': (2, 3.9)}
BLUE, RED, GRAY, GREEN = '#26598c', '#b34432', '#56616a', '#33795a'


def at_clock(series, t, continuous=False):
    ts, vals = np.atleast_1d(series['t']), np.atleast_1d(series['y'])
    if np.array_equal(t,ts):
        return vals
    if len(ts) == 1:
        return np.full_like(t, vals[0])
    if continuous:
        return np.interp(t,ts,vals)
    return vals[np.maximum(0,np.searchsorted(ts,t,side='right')-1)]


def series_metrics(t, y, where):
    z = y[where]
    peak = np.argmax(abs(z))
    return {'rms':float(np.sqrt(np.mean(z*z))), 'max_abs':float(abs(z[peak])),
            'max_abs_at_s':float(t[where][peak]), 'min':float(z.min()), 'max':float(z.max())}


def episodes(t, mask):
    edges = np.flatnonzero(np.diff(np.r_[False,mask[:-1],False]))
    if not len(edges):
        return dict(total_s=0, longest_s=0, top_spans=[], first_s=None)
    starts, stops = t[edges[::2]], t[edges[1::2]]
    duration = stops-starts
    top = sorted(zip(starts,stops,duration),key=lambda s:-s[2])[:4]
    return dict(total_s=float(duration.sum()),longest_s=float(duration.max()),
                top_spans=top,first_s=float(starts[0]))


def snap(g, time):
    i = int(np.argmin(abs(g['t']-time)))
    keys = ('t','speed','extq','dr','id','qr','iq','mref','torque','ud','uq',
            'uqlim','reqd','reqq','radial','negq','negq_new','switch4','eu_raw','eu','enorm')
    return {key:float(g[key][i]) for key in keys}


def read(case):
    folder = WORK/case
    cfg = json.loads((folder/'config.json').read_text())
    data = loadmat(folder/'raw_work.mat',simplify_cells=True)['data']
    t = data['ref']['t']
    assert t[-1] == 4 and np.all(np.diff(t)>0)
    g = {key:at_clock(value,t,key in ('speed','torque'))
         for key,value in data.items() if key not in ('ref','abc')}
    g['t'] = t
    g['dr'],g['qr'] = data['ref']['y'].T
    assert all(np.isfinite(y).all() for y in g.values())
    psi = cfg['Psi']*(1+cfg['deltaPsi'])
    ld = cfg['Ld']*(1+cfg['deltaLd'])
    lq = cfg['Lq']*(1+cfg['deltaLq'])
    g['mref'] = 1.5*cfg['PolePairs']*(psi+(ld-lq)*g['dr'])*g['qr']
    g['ed'],g['eq'],g['em'] = g['id']-g['dr'],g['iq']-g['qr'],g['torque']-g['mref']
    g['reqd'],g['reqq'] = g['rawd']-g['dcomp'],g['rawq']+g['qcomp']
    g['uidealbranch'] = -np.maximum(g['reqq'],g['uq'])
    g['eideal'] = np.maximum(g['radial'],g['uidealbranch'])
    g['eold'] = np.maximum(g['radial'],-g['uq'])
    g['enew'] = np.maximum(g['radial'],-g['uqlim'])
    umax = cfg['VDC']*cfg['mMaxCurrent']/np.sqrt(3)
    tol = .01
    corner = (abs(abs(g['ud'])-umax)<tol)&(abs(g['uq'])<.1)
    flags = {'d_corner_positive':corner&(g['ud']>0),'d_corner_negative':corner&(g['ud']<0),
             'q_above_max':g['reqq']>g['uqlim']+tol,'q_below_min':g['reqq']<-g['uqlim']-tol,
             'iq_error_gt_100A':abs(g['eq'])>100,'id_error_gt_100A':abs(g['ed'])>100,
             'opposite_torque_sign_both_gt_1Nm':(g['mref']*g['torque']<0)&(abs(g['torque'])>1)&(abs(g['mref'])>1),
             'logic_diff_on_same_path_gt_0p1V':abs(g['enew']-g['eold'])>.1,
             'logic_diff_without_q_saturation':(abs(g['enew']-g['eold'])>.1)&(abs(g['reqq']-g['uq'])<=.01),
             'logic_diff_with_negative_applied':(abs(g['enew']-g['eold'])>.1)&(g['uq']<0)}
    checks = {
        'Applied_d_vs_limited_PI_with_decoupling_V':np.max(abs(g['ud']-(g['pidlimd']-g['dcomp']))),
        'Applied_q_vs_limited_PI_with_decoupling_V':np.max(abs(g['uq']-(g['pidlimq']+g['qcomp']))),
        'positive_bound_vs_export_V':np.max(abs(g['uqlim']-g['branch_bound'])),
        'max3_vs_positive_bound_V':np.max(abs(g['max3']-g['uqlim'])),
        'max3_equal_bound_within_1e_9V_fraction':np.mean(abs(g['max3']-g['uqlim'])<=1e-9),
        'req_equals_signed_command_within_0p01V_fraction':np.mean(abs(g['reqq']-g['uq'])<=.01),
        'max3_vs_signed_req_if_intended_V':np.max(abs(g['max3']-np.maximum(g['reqq'],g['uq']))),
        'old_F06_branch_vs_minus_issued_V':np.max(abs(g['negq']+g['uq'])),
        'switch_vs_branch_V':np.max(abs(g['switch4']-g['negq' if case=='sw1' else 'negq_new'])),
        'actual_e_vs_reconstructed_V':np.max(abs(g['eu_raw']-g['eold' if case=='sw1' else 'enew'])),
        'max_overshoot_abs_issued_q_beyond_bound_V':np.max(abs(g['uq'])-g['uqlim']),
    }
    phase=data['abc']['y']; ta=data['abc']['t']
    phys=np.sqrt((2/3)*np.square(phase).sum(axis=1))
    maxid=np.argmax(phys)
    stats={'cfg':cfg,'checks':checks,'physical_peak':{'I_A':phys[maxid], 't_s':ta[maxid]},
           'max_reference_A':float(np.hypot(g['dr'],g['qr']).max()),'windows':{}}
    for name,(a,b) in WINDOWS.items():
        mask = (t>=a)&(t<b)
        pa = (ta>=a)&(ta<b)
        stats['windows'][name] = {'signals':{k:series_metrics(t,g[k],mask) for k in ('ed','eq','em','enorm')},
            'flags':{k:episodes(t,mask&f) for k,f in flags.items()},
            'physical_peak_A':float(phys[pa].max()),
            'physical_above_441':episodes(ta,pa&(phys>441))}
    stats['at_full_d_and_zero_q_ref'] = episodes(t,(abs(g['dr']+cfg['Is_max'])<1e-6)&(abs(g['qr'])<1e-6))
    rs = cfg['Rs']*(1+cfg['deltaRs'])
    we = cfg['PolePairs']*g['speed']
    qsteady = (rs*(g['uq']-we*psi)-we*ld*g['ud'])/(rs*rs+we*we*ld*lq)
    plateau = (t>=2.5)&(t<3.75)
    stats['frozen_Udq_2p5_3p75'] = dict(iq_residual_RMS_A=float(np.sqrt(np.mean((qsteady[plateau]-g['iq'][plateau])**2))),
                                         measured_range_A=[float(g['iq'][plateau].min()), float(g['iq'][plateau].max())])
    slope = (t>=1.65)&(t<2.35)
    stats['mean_dref_slope_1p65_2p35_Aps'] = float((g['dr'][slope][-1]-g['dr'][slope][0])/(t[slope][-1]-t[slope][0]))
    return g,stats


def reduce_plot(g, step=25):
    # Mean and extrema in 0.25 ms bins, exact numerical metrics use all samples.
    t = g['t']
    n = (len(t)-1)//step*step
    result = {'t':t[:n].reshape(-1,step).mean(axis=1)}
    keys=('extq','dr','id','qr','iq','mref','torque','ed','eq','em','speed','ud','uq',
          'uqlim','reqd','reqq','radial','negq','negq_new','switch4','eu_raw','eu','enorm','eideal')
    for k in keys:
        bins=g[k][:n].reshape(-1,step)
        result[k]=np.vstack([bins.mean(axis=1),bins.min(axis=1),bins.max(axis=1)]).astype('float32')
    return result


def compare(data, stats):
    a,b = data['sw1'],data['sw0']
    t=a['t']
    assert np.array_equal(t,b['t'])
    binned = stats['sw0']['windows']['after_start']['signals']['em']
    worst = binned['max_abs_at_s']
    differences = {}
    for signal,threshold in [('eu_raw',.1),('dr',1),('iq',5),('torque',10)]:
        d=abs(a[signal]-b[signal])
        differences[signal]={'threshold':threshold,
            'after_start':episodes(t,(t>=.05)&(d>threshold)),
            'with_start':episodes(t,d>threshold)}
    moments = np.unique(np.r_[worst, .05,1.155,1.6,1.8,2.12778,2.3,2.625,2.8,3.,
                              [v['after_start']['first_s'] for v in differences.values() if v['after_start']['first_s'] is not None]])
    for c,g in data.items():
        delta=np.abs(g['enew']-g['eold'])
        extra=[]
        for ok in [(t>=.05)&(abs(g['uq']-g['reqq'])<=.01)&(g['uq']<0),
                   (t>=.05)&(abs(g['uq']-g['reqq'])<=.01),
                   (t>=.05)&(g['uq']<0)]:
            if ok.any():
                i=np.argmax(np.where(ok,delta,-np.inf))
                extra.append(t[i])
        stats[c]['snapshots']=[snap(g,s) for s in np.unique(np.r_[moments,extra])]
    return {'differences':differences,'worst_torque_after_start_s':worst}


def curve(ax,z,k,color,label,ls='-'):
    t=z['t']; mid,lo,hi=z[k]
    ax.fill_between(t,lo,hi,color=color,alpha=.13,linewidth=0)
    ax.plot(t,mid,color=color,lw=1.2,ls=ls,label=label)


def figure(rows,z,filename,title,xlim=None):
    fig,axes=plt.subplots(len(rows),2,figsize=(13.5,9.8),sharex=True,sharey='row',layout='constrained')
    for col,c in enumerate(('sw1','sw0')):
        axes[0,col].set_title(LABELS[c])
        for row,(ylabel,series) in enumerate(rows):
            ax=axes[row,col]
            for k,color,label,style in series:
                curve(ax,z[c],k,color,label,style)
            if filename!='onset.png' or row<2:
                ax.axhline(0,color='#697277',lw=.65)
            ax.grid(alpha=.22)
            ax.legend(loc='upper left',ncols=2,fontsize=8)
            if col==0: ax.set_ylabel(ylabel)
            if xlim is not None: ax.set_xlim(*xlim)
        axes[-1,col].set_xlabel('Время, с')
    fig.suptitle(title,fontsize=13)
    FIG.mkdir(parents=True,exist_ok=True)
    fig.savefig(FIG/filename,dpi=140)
    plt.close(fig)


def draw(z,details):
    rows=[('Ток q, А',[('iq',BLUE,'Обратная связь','-'),('qr',RED,'Конечное задание','--')]),
          ('Ток d, А',[('id',BLUE,'Обратная связь','-'),('dr',RED,'Конечное задание','--')]),
          ('Момент, Н·м',[('torque',BLUE,'Датчик','-'),('mref',RED,'По конечному заданию','--')]),
          ('Ошибка момента, Н·м',[('em',RED,'Датчик минус задание','-')])]
    figure(rows,z,'tracking.png','F06. Две позиции Manual Switch4 при Kψ = 200')
    beg,end=details['zoom_s']
    rows=[('Напряжение q, В',[('reqq',RED,'Полный запрос до ограничения','-'),('uq',BLUE,'Выданная команда','-')]),
          ('Напряжение q, В',[('uq',BLUE,'Выданная команда','-'),('uqlim',GRAY,'Положительная граница','--')]),
          ('Ошибка ОП, В',[('radial',GRAY,'По модулю напряжения','--'),('eu_raw',GREEN,'Сырой выход Max2','-'),('eu',BLUE,'После ФНЧ','-')]),
          ('Ток q, А',[('iq',BLUE,'Обратная связь','-'),('qr',RED,'Конечное задание','--')])]
    figure(rows,z,'selection.png','Запрос до ограничения, доступный q-бюджет и коррекция ОП', (beg,end))


def draw_onset(cases):
    rows=[('Напряжение, В',[('uq',BLUE,'Выданное Uq','-'),('uqlim',GRAY,'Положительная граница','--')]),
          ('Ошибка ОП, В',[('radial',GRAY,'По модулю','--'),('negq',RED,'−Uq выданное',':'),
                           ('eu_raw',GREEN,'Сырой выход Max2','-')]),
          ('Ток d, А',[('dr',RED,'Конечное задание','--'),('id',BLUE,'Обратная связь','-')]),
          ('Ток q, А',[('qr',RED,'Конечное задание','--'),('iq',BLUE,'Обратная связь','-')])]
    figure(rows,cases,'onset.png','Первое расхождение при 832 рад/с. Время в секундах, каждый отсчёт FOC')


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--plot-only',action='store_true'); args=p.parse_args()
    if not args.plot_only:
        data,stats={},{}
        for case in LABELS:
            data[case],stats[case]=read(case)
        diff=compare(data,stats)
        # Include the worst event and the largest wrong-sign torque interval after startup.
        tm = diff['worst_torque_after_start_s']
        records = stats['sw0']['windows']['after_start']['flags']
        spans=records['opposite_torque_sign_both_gt_1Nm']['top_spans']
        anchor=spans[0][0] if spans and abs(spans[0][0]-tm)<1.4 else tm
        diff['zoom_s']=[max(0.,min(anchor,tm)-.13),min(4.,max(anchor,tm)+.1)]
        info={'method':'Errors measured minus final references on FOC grid. Torque sensor and actual machine parameters. Intervals [start, stop). Native physical current from sqrt(2/3 sum(iabc^2)). Bins for plots only.',
              'pair':diff,'cases':stats}
        (HERE/'metrics.json').write_text(json.dumps(info,indent=2,ensure_ascii=False)+'\n')
        for case in LABELS:
            np.savez_compressed(HERE/(case+'.npz'),**reduce_plot(data[case]))
            g=data[case]
            first=diff['differences']['eu_raw']['after_start']['first_s']
            if first is not None:
                early=(g['t']>=first-.00055)&(g['t']<=first+.0033)
                series = {k:np.tile(g[k][early],(3,1)) for k in
                          ('uq','uqlim','radial','negq','eu_raw','dr','id','qr','iq')}
                np.savez_compressed(HERE/(case+'_onset.npz'),t=g['t'][early],**series)
    info=json.loads((HERE/'metrics.json').read_text())
    with np.load(HERE/'sw0.npz') as z0,np.load(HERE/'sw1.npz') as z1:
        draw({'sw0':z0,'sw1':z1},info['pair'])
    if info['pair']['differences']['eu_raw']['after_start']['first_s'] is not None:
        with np.load(HERE/'sw0_onset.npz') as z0,np.load(HERE/'sw1_onset.npz') as z1:
            draw_onset({'sw0':z0,'sw1':z1})
