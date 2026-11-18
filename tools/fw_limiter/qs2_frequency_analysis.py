"""Closed-loop q-reference multisine response, not an open-loop margin test."""
from pathlib import Path
import argparse,json,os
os.environ.setdefault('MPLCONFIGDIR','/tmp/qs2-matplotlib')
import numpy as np
from scipy.io import loadmat
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from quasistatic_analysis import aligned


def mechanics_check():
    """Continuous, unsaturated approximation; not a Simscape speed-loop test."""
    inertia=.1;kt=1.5*11*.1024;speed_tau=10/12000;current_bw=3000
    settings=[('saved',5,1)]
    for hz in [2,5]:
        wn=2*np.pi*hz
        settings.append((f'speed_{hz}Hz',2*.8*wn*inertia/kt,wn**2*inertia/kt))
    result={}
    for name,kp,ki in settings:
        forward_den=inertia*np.polymul([1,0],np.polymul([1,0],[1,current_bw]))
        forward_num=kt*current_bw*np.array([kp,ki])
        denominator=np.polyadd(np.polymul(forward_den,[speed_tau,1]),forward_num)
        poles=np.roots(denominator);assert np.all(poles.real<0)
        result[name]=dict(J=inertia,Kt=kt,P=kp,I=ki,
            closedLoopPoles=[[float(p.real),float(p.imag)] for p in poles],
            scope='Continuous unsaturated model: current bandwidth 3000 rad/s; speed filter 0.833 ms; B=0; no FW/current limits/load resonances.')
    return result


def analyse(root,tag):
    folder=root/tag;r=loadmat(folder/f'aug_{tag}.mat',simplify_cells=True)
    cfg=json.loads((folder/'probe.json').read_text());freq=np.array(cfg['frequenciesHz'])
    native={k:v for k,v in r.items() if isinstance(v,dict) and 't' in v}
    assert r['completed'] and r['finalTime']==6 and all(np.isfinite(v['y']).all() for v in native.values())
    t=r['Id']['t'];ref=aligned(r['Iref_dq'],t);q=r['Iq']['y'];idv=r['Id']['y'];out=[]
    for lo,hi in cfg['windows']:
        m=(t>=lo)&(t<hi);tt=t[m];X=np.column_stack([np.ones(tt.size),tt-tt.mean(),np.sin(2*np.pi*tt[:,None]*freq),np.cos(2*np.pi*tt[:,None]*freq)])
        values=np.column_stack([ref[m,1],q[m],idv[m]])
        coef=np.linalg.lstsq(X,values,rcond=None)[0];phasor=coef[2+len(freq):]-1j*coef[2:2+len(freq)]
        h=phasor[:,1]/phasor[:,0];hd=phasor[:,2]/phasor[:,0]
        qerror=float(np.max(abs(ref[m,1]-aligned(r['Iq_request'],tt))))
        upper=aligned(r['PI_q_upper'],tt);lower=aligned(r['PI_q_lower'],tt);raw=aligned(r['PI_q_raw'],tt)
        qunsat=bool(np.all((raw<upper-1e-3)&(raw>lower+1e-3)))
        assert qerror<1e-8 and qunsat,'Reference or PI saturation invalidates small-signal test.'
        result=dict(window=[lo,hi],speed=float(np.mean(aligned(r['speed'],tt))),frequenciesHz=freq.tolist(),
            magnitudeDB=(20*np.log10(abs(h))).tolist(),phaseDeg=np.angle(h,deg=True).tolist(),
            crossDAmplitude=abs(hd).tolist(),requestLimiterError=qerror,qPIUnsaturated=qunsat,
            rmsResidualQ=float(np.sqrt(np.mean((values[:,1]-X@coef[:,1])**2))))
        out.append(result)
        print(tag,round(result['speed'],3),'gainDB',np.round(result['magnitudeDB'],2),'phase',np.round(result['phaseDeg'],1))
    return dict(config=cfg,signalCount=len(native),completed=True,finite=True,measurements=out)


def main(root):
    out=root/'analysis';out.mkdir(exist_ok=True)
    result={tag:analyse(root,tag) for tag in ['fr6000','fr3000']}
    (out/'frequency_response.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    (out/'speed_linear_check.json').write_text(json.dumps(mechanics_check(),indent=2)+'\n')
    fig,axs=plt.subplots(2,3,figsize=(15,8),sharex=True,layout='constrained')
    for tag,r in result.items():
        for j,m in enumerate(r['measurements']):
            label=f"ωb = {r['config']['bandwidthRadS']} рад/с"
            axs[0,j].semilogx(m['frequenciesHz'],m['magnitudeDB'],'o-',label=label)
            axs[1,j].semilogx(m['frequenciesHz'],m['phaseDeg'],'o-',label=label)
            axs[0,j].set_title(f"ωm = {m['speed']:.1f} рад/с")
    for j in range(3):
        axs[0,j].axhline(-3,color='grey',ls=':');axs[1,j].axhline(-90,color='grey',ls=':')
        axs[1,j].set_xlabel('Частота возмущения задания, Гц')
    for ax in axs.flat:ax.grid(alpha=.25,which='both');ax.legend(fontsize=9)
    axs[0,0].set_ylabel('Iq / Iqref, дБ');axs[1,0].set_ylabel('Фаза, градусы')
    fig.suptitle('Измеренный отклик замкнутого контура q · 12 кГц · малый сигнал 0,3 А на частоту\nПолоса по уровню −3 дБ и запас по фазе разомкнутого контура — разные величины')
    fig.savefig(out/'qs2_frequency_response.png',dpi=145);plt.close(fig)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);a=p.parse_args();main(a.root)
