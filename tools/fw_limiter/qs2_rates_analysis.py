"""Compare QS2 timing cases, retaining native-grid physical torque ripple."""
from pathlib import Path
import argparse
import hashlib
import json
import os
os.environ.setdefault('MPLCONFIGDIR','/tmp/qs2-matplotlib')
import numpy as np
from scipy.io import loadmat
from scipy.signal import periodogram
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from quasistatic_analysis import aligned


def stats(t,y):
    t=np.asarray(t);y=np.asarray(y)
    mean=np.trapezoid(y,t)/(t[-1]-t[0])
    return dict(mean=float(mean),min=float(y.min()),max=float(y.max()),
                pp=float(np.ptp(y)),rms_ac=float(np.sqrt(np.trapezoid((y-mean)**2,t)/(t[-1]-t[0]))))


def analyse(path,out):
    r=loadmat(path,simplify_cells=True);p=r['parameters']
    assert r['completed'] and r['finalTime']==8 and r['decimation']==1
    native={k:v for k,v in r.items() if isinstance(v,dict) and 't' in v and 'y' in v}
    assert all(np.isfinite(s['y']).all() and np.isfinite(s['t']).all() for s in native.values())
    t=r['Id']['t'];d={k:aligned(v,t) for k,v in native.items() if np.asarray(v['y']).ndim<=1}
    ref=aligned(r['Iref_dq'],t);d['Idref']=ref[:,0];d['Iqref']=ref[:,1]
    d['Iabs']=np.hypot(d['Id'],d['Iq']);d['de']=d['Id']-d['Idref'];d['qe']=d['Iq']-d['Iqref']
    d['Vabs']=np.hypot(d['Ud'],d['Uq']);w=p['PolePairs']*d['speed']
    d['fw_sensitivity']=(d['Ud']*p['Rs']/p['Ld']+d['Uq']*w)/np.maximum(d['Vabs'],1)
    d['fw_local_hz']=d['fw_sensitivity']*aligned(r['fw_inputs'],t)[:,5]/np.maximum(d['Vs_max'],1)/(2*np.pi)
    # Native physical grid, not sample-and-hold dq observations.
    tn=r['torque']['t'];torque=r['torque']['y'];power=r['P_mech_sensor']['y']/1000
    np.testing.assert_array_equal(tn,r['P_mech_sensor']['t'])
    np.testing.assert_array_equal(tn,r['phase_current']['t'])
    theta=r['theta_mech']['y']*p['PolePairs'];iabc=r['phase_current']['y']
    alpha=(2*iabc[:,0]-iabc[:,1]-iabc[:,2])/3;beta=(iabc[:,1]-iabc[:,2])/np.sqrt(3)
    idn=alpha*np.cos(theta)+beta*np.sin(theta);iqn=-alpha*np.sin(theta)+beta*np.cos(theta)
    te=1.5*p['PolePairs']*(p['Psi']+(p['Ld']-p['Lq'])*idn)*iqn
    torque_res=float(np.max(abs(te-torque)))
    # Simscape outputs and angle reconstruction have numerical interpolation
    # error. 0.01 Nm is below 0.002% of the roughly 500 Nm operating scale.
    assert torque_res<.01,f'Phase-current/torque residual is {torque_res} Nm.'
    windows={}
    for name,lo,hi in [('w104',1.5,1.9),('fw_entry',2.3,2.4),('w408',3.5,4),('w832_early',5.5,6),('w832_late',7.5,8)]:
        m=(t>=lo)&(t<hi);mn=(tn>=lo)&(tn<hi)
        windows[name]={k:stats(t[m],d[k][m]) for k in ['speed','Id','Iq','Idref','Iqref','Iabs','de','qe','Ud','Uq','Lq_used','Psi_used','fw_local_hz']}
        for key,y in [('torque_native',torque),('power_native_kW',power),('Id_native',idn),('Iq_native',iqn),('Iabs_native',np.hypot(idn,iqn))]:
            windows[name][key]=stats(tn[mn],y[mn])
        # Uniform interpolation only for identifying the dominant physical ripple.
        ts=np.arange(lo,hi,2e-6);ys=np.interp(ts,tn,torque)
        f,s=periodogram(ys,fs=5e5);inds=np.flatnonzero(f>10)
        ix=inds[np.argmax(s[inds])]
        windows[name]['torque_dominant_hz']=float(f[ix])
    summary=dict(sourceSha256=r['sourceSha256'],matSha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        completed=True,finite=True,signalCount=len(native),parameters=p,
        characteristicCurrent=p['Psi']/p['Ld'],idReferenceResidual=float(abs(d['Idref']-d['Idreq']).max()),
        nativeTorqueEquationResidual=torque_res,peakSampledCurrent=float(d['Iabs'].max()),
        peakNativeCurrent=float(np.hypot(idn,iqn).max()),maxDTrackingError=float(abs(d['de'][t>.1]).max()),
        maxQTrackingError=float(abs(d['qe'][t>.1]).max()),windows=windows)
    out.mkdir(parents=True,exist_ok=True)
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    # Save all controller samples and selected dense physical windows for plots.
    keep=['speed','Id','Iq','Idref','Iqref','Iabs','de','qe','Ud','Uq','Lq_used','Psi_used','Psi_trim','Psi_d_ff','fw_local_hz','Uq_limit']
    short=(tn>=7.995)&(tn<=8)
    # A 1 ms envelope preserves switching ripple in the 8 s overview.
    bins=np.floor(tn*1000).astype(int);beg=np.r_[0,np.flatnonzero(np.diff(bins))+1]
    pe_lo=np.minimum.reduceat(power,beg);pe_hi=np.maximum.reduceat(power,beg)
    np.savez_compressed(out/'plot_data.npz',t=t,**{k:d[k] for k in keep},tn=tn[short],
        torque=torque[short],power=power[short],id_native=idn[short],iq_native=iqn[short],
        env_t=bins[beg]/1000,env_pmin=pe_lo,env_pmax=pe_hi)
    print(path.parent.name, 'peak native A',round(summary['peakNativeCurrent'],3),
          'late power kW',summary['windows']['w832_late']['power_native_kW'])
    return summary


def figures(root,cases):
    data={c:np.load(root/c/'plot_data.npz') for c in cases}
    a=data['baseline'];t=a['t'];fig,axs=plt.subplots(5,1,figsize=(13,13),sharex=True,layout='constrained')
    axs[0].plot(t,a['speed']);axs[0].set_ylabel('ωm, рад/с')
    for key in ['Id','Idref','Iq','Iqref']:axs[1].plot(t,a[key],label=key,lw=.8)
    axs[1].set_ylabel('Токи dq, А');axs[1].legend(ncol=4)
    axs[2].plot(t,a['Iabs'],label='|I| в отсчётах FOC');axs[2].axhline(.1024/.00031,color='k',ls=':',label='Ich = 330,32 А');axs[2].set_ylabel('|I|, А');axs[2].legend()
    for key in ['Ud','Uq','Uq_limit']:axs[3].plot(t,a[key],label=key,lw=.8)
    axs[3].set_ylabel('Напряжение, В');axs[3].legend(ncol=3)
    axs[4].fill_between(a['env_t'],a['env_pmin'],a['env_pmax'],alpha=.7,label='Мощность T·ωm: min/max за 1 мс')
    axs[4].set_ylabel('Мощность, кВт');axs[4].legend();axs[4].set_xlabel('Время, с')
    for ax in axs:ax.grid(alpha=.25)
    fig.suptitle('QS2: исходный профиль и пульсации между отсчётами регулятора')
    fig.savefig(root/'qs2_overview.png',dpi=140);plt.close(fig)
    fig,axs=plt.subplots(3,1,figsize=(13,10),sharex=True,layout='constrained')
    for c,a in data.items():
        axs[0].plot((a['tn']-7.995)*1e3,a['torque'],label=c,lw=.85)
        axs[1].plot((a['tn']-7.995)*1e3,a['iq_native'],label=c,lw=.85)
        m=a['t']>=7.995;axs[2].plot((a['t'][m]-7.995)*1e3,a['Iq'][m],label=c,lw=.85,marker='.',ms=2)
    for ax,lab in zip(axs,['Момент физический, Н·м','Iq физический, А','Iq в отсчётах FOC, А']):
        ax.grid(alpha=.25);ax.set_ylabel(lab);ax.legend(ncol=3)
    axs[-1].set_xlabel('Время относительно 7,995 с, мс');axs[-1].set_xlim(0,5)
    fig.suptitle('QS2, 832 рад/с: физическая пульсация и её видимость в дискретном логе')
    fig.savefig(root/'qs2_rate_comparison.png',dpi=140);plt.close(fig)


if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('root',type=Path);ap.add_argument('--cases',nargs='+',default=['baseline']);a=ap.parse_args()
    for case in a.cases:
        path=a.root/case/('aug_quasistatic_saved.mat' if case=='baseline' else f'aug_{case}.mat')
        analyse(path,a.root/'analysis'/case)
    figures(a.root/'analysis',a.cases)
