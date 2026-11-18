"""Diagnose the saved Id=0 experiment without changing control logic.

The legacy tag Idreq is an inactive d-command for VectorBase in this
experiment, but is still used by the current circle and the outer FF branch.
Iref_dq is the observation of the actual current-controller inputs.
"""
from pathlib import Path
from argparse import ArgumentParser
import hashlib
import json
import numpy as np
from scipy.io import loadmat
from scipy.integrate import cumulative_trapezoid
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+'\n')


def aligned(signal, t, method='previous'):
    x=np.atleast_1d(signal['t']); y=np.asarray(signal['y'])
    if x.size==1:
        return np.full(t.shape, y.item()) if y.size==1 else np.broadcast_to(y, (t.size,*y.shape))
    assert y.shape[0]==x.size and np.all(np.diff(x)>=0)
    if method=='linear':
        if y.ndim==1:return np.interp(t,x,y)
        return np.column_stack([np.interp(t,x,y[:,i]) for i in range(y.shape[1])])
    return y[np.maximum(0,np.searchsorted(x,t,side='right')-1)]


def analyse(root, out):
    path=root/'aug_quasistatic_saved.mat'
    r=loadmat(path,simplify_cells=True);p=r['parameters']
    assert r['completed'] and r['finalTime']==8 and r['decimation']==1
    native={k:v for k,v in r.items() if isinstance(v,dict) and 't' in v and 'y' in v}
    assert all(np.isfinite(s['t']).all() and np.isfinite(s['y']).all() for s in native.values())
    t=np.asarray(r['Id']['t']); d={k:aligned(v,t) for k,v in native.items()}
    d['Idref_actual']=d['Iref_dq'][:,0];d['Iqref_actual']=d['Iref_dq'][:,1]
    assert np.max(abs(d['Idref_actual']))==0 and np.max(abs(d['Iq_request']-300))==0
    np.testing.assert_allclose(d['Iqref_actual'],d['Iqreq'],atol=1e-10)
    d['Iabs']=np.hypot(d['Id'],d['Iq'])
    d['de_actual']=d['Id']-d['Idref_actual'];d['qe_actual']=d['Iq']-d['Iqref_actual']
    w=d['speed']*p['PolePairs'];Ld=p['Ld']*(1+p['deltaLd']);Lq=p['Lq']*(1+p['deltaLq'])
    psi=p['Psi']*(1+p['deltaPsi']);Rs=p['Rs']*(1+p['deltaRs'])
    full=p['VDC']*p['mMaxCurrent']/np.sqrt(3);dlim=.98*full
    d['EMF']=w*psi;d['Ufull']=np.full(t.shape,full)
    d['Vcommand']=np.hypot(d['Ud'],d['Uq'])
    d['Urequired_pair_id0']=np.hypot(-w*Lq*d['Iqref_actual'],Rs*d['Iqref_actual']+w*psi)
    # Exact steady voltage roots for fixed Id=0. No positive solution is
    # distinct from no real solution of either current sign.
    a=Rs**2+(w*Lq)**2;b=2*Rs*w*psi;c=(w*psi)**2-full**2
    disc=b*b-4*a*c
    d['Iq_feasible_id0_positive']=np.where((disc>=0)&(c<=0),np.maximum(0,(-b+np.sqrt(np.maximum(0,disc)))/(2*a)),0)
    d['no_id0_equilibrium']=disc<0
    d['Te_equation']=1.5*p['PolePairs']*(psi+(Ld-Lq)*d['Id'])*d['Iq']
    d['P_em_kw']=d['Te_equation']*d['speed']/1000
    d['P_terminal_kw']=d['P_elec_calc']/1000
    d['P_sensor_kw']=d['P_mech_sensor']/1000
    d['q_voltage_margin']=d['Uq_limit']-d['EMF']
    # Compare the logged limiter arithmetic, including its reserve and floor.
    checks={
      'IdrefActualMaxAbs':float(np.max(abs(d['Idref_actual']))),
      'requestQResidual':float(np.max(abs(d['Iq_request']-300))),
      'usedPsiEqualsEstimate':float(np.max(abs(d['Psi_used']-d['Psi_est']))),
      'usedLqEqualsEstimate':float(np.max(abs(d['Lq_used']-d['Lq_est']))),
      'qCircleResidual':float(np.max(abs(d['Iq_curLim']-np.sqrt(np.maximum(0,p['Is_max']**2-d['Idreq']**2))))),
      'qVoltageFormulaResidual':float(np.max(abs(d['Iq_voltLim_used']-.95*d['Vs_max']/(np.abs(d['w_el_sat'])*d['Lq_used'])))),
      'qBudgetSqrtResidual':float(np.max(abs(d['Uq_limit']-np.sqrt(np.maximum(.001,d['q_budget_square_raw']))))),
      'qBudgetSquareResidualAfterStart':float(np.max(abs(d['q_budget_square_raw'][t>.1] - ((p['mMaxCurrent']*d['Vdc_filt'][t>.1]/np.sqrt(3))**2-d['Ud'][t>.1]**2)))),
      'qPiLimitWidthResidual':float(np.max(abs(d['PI_q_upper']-d['PI_q_lower']-2*d['Uq_limit']))),
      'dPiLimitWidthResidual':float(np.max(abs(d['PI_d_upper']-d['PI_d_lower']-2*d['Ulim']))),
      'qReferenceMinimum':float(d['Iqref_actual'].min()),
      'selectedIdMismatchMax':float(np.max(abs(d['Idreq']-d['Idref_actual']))),
    }
    # Subsystem4 outputs [Uab,Ubc,Uca], confirmed from sensor connections.
    # Reconstruct phase-to-floating-neutral voltage before computing power.
    # Use the physical network timestamps: reconstructing switched source
    # voltages from another grid loses the solver's edge-side convention.
    ti=np.asarray(r['phase_current']['t']);iabc=r['phase_current']['y']
    np.testing.assert_array_equal(ti,r['phase_voltage']['t'])
    vll=r['phase_voltage']['y']
    vphase=np.column_stack((vll[:,0]-vll[:,2],vll[:,1]-vll[:,0],vll[:,2]-vll[:,1]))/3
    pe=np.sum(vphase*iabc,axis=1);pc=aligned(r['P_elec_calc'],ti)
    tau=p['FocDiscrTime']*20
    # Voltage is held between source updates. Left-interval voltage avoids
    # smearing a jump over the preceding solver interval as trapezoids do.
    pe_energy=np.r_[0,np.cumsum(np.sum(vphase[:-1]*(iabc[:-1]+iabc[1:])/2,axis=1)*np.diff(ti))]
    closure=pe_energy-cumulative_trapezoid(pc,ti,initial=0)-tau*(pc-pc[0])
    checks['powerFilterIntegralClosureMaxJ']=float(np.max(abs(closure)))
    checks['measuredLineVoltageSumMaxV']=float(np.max(abs(np.sum(vll,axis=1))))
    checks['phaseCurrentSumMaxA']=float(np.max(abs(np.sum(iabc,axis=1))))
    power_windows={}
    for name,lo,hi in [('before',1.5,1.9),('generation_408',3.5,4),('generation_612',7.5,8)]:
        m=(ti>=lo)&(ti<hi);tt=ti[m];duration=tt[-1]-tt[0]
        mech=aligned(r['P_mech_sensor'],tt);copper=Rs*np.sum(iabc[m]**2,axis=1)
        avg=lambda values:float(np.trapezoid(values,tt)/duration)
        ix=np.flatnonzero(m)
        pterm=float((pe_energy[ix[-1]]-pe_energy[ix[0]])/duration)
        power_windows[name]={'start':float(tt[0]),'end':float(tt[-1]),
            'terminalW':pterm,'calculatedFilteredW':avg(pc[m]),
            'mechanicalSensorW':avg(mech),'copperW':avg(copper),
            'powerMinusMechanicalMinusCopperW':pterm-avg(mech+copper)}
    # These matrices describe the equilibrium for the saturated command
    # corner in the continuous dq model, not exact converter terminal dq.
    den=Rs**2+w*w*Ld*Lq
    d['Id_corner_steady']=(Rs*dlim+w*Lq*(np.sqrt(full**2-dlim**2)-w*psi))/den
    d['Iq_corner_steady']=(-w*Ld*dlim+Rs*(np.sqrt(full**2-dlim**2)-w*psi))/den
    keys=['speed','Idref_actual','Idreq','Iq_request','Iqref_actual','Id','Iq','Iabs',
          'Iq_curLim','Iq_voltLim_used','Iq_feasible_id0_positive','EMF','Ud','Uq','Uq_limit',
          'Urequired_pair_id0','integrator_d','integrator_q','Psi_used','Lq_used',
          'P_terminal_kw','P_em_kw','P_sensor_kw','Id_corner_steady','Iq_corner_steady']
    def snap(index):return {'time':float(t[index]),**{k:float(d[k][index]) for k in keys}}
    def first(mask):
        ix=np.flatnonzero((t>1.9)&mask)
        return snap(ix[0]) if ix.size else None
    events={
      'referencePairExceedsFullVoltage':first(d['Urequired_pair_id0']>full),
      'qUpperSaturation':first((abs(d['Uq']-d['Uq_limit'])<1e-7)&(d['Uq_raw']>d['Uq_limit']+1e-4)),
      'iqTrackingErrorAbove1A':first(abs(d['qe_actual'])>1),
      'iqReferenceStartsDecreasing':first(d['Iqref_actual']<299.99),
      'emfExceedsFullVoltage':first(d['EMF']>full),
      'iqBecomesNegative':first(d['Iq']<0),
      'terminalPowerNegativeOver1kW':first(d['P_terminal_kw'] < -1),
      'dPositiveSaturation':first((abs(d['Ud']-dlim)<1e-7)&(d['Ud_raw']>dlim+1e-4)),
      'currentExceeds441A':first(d['Iabs']>441),
      'peakCurrentAfterStart':snap(np.flatnonzero(t>1.9)[np.argmax(d['Iabs'][t>1.9])]),
    }
    samples=[snap(np.searchsorted(t,tt)) for tt in (2,2.15,2.2,2.3,2.35,2.38,2.39,2.4,2.41,2.45,2.5,3,4,6,8)]
    windows={}
    for name,lo,hi in [('before',1.5,1.9),('generation_408',3.5,4),('generation_612',7.5,8)]:
        mask=(t>=lo)&(t<hi)
        windows[name]={k:{'mean':float(d[k][mask].mean()),'min':float(d[k][mask].min()),'max':float(d[k][mask].max())} for k in keys}
    h=hashlib.sha256();
    with path.open('rb') as f:
        h=hashlib.file_digest(f,'sha256')
    result={'sourceSha256':r['sourceSha256'],'matSha256':h.hexdigest(),
            'parameters':p,'duration':8,'signalCount':len(native),'completed':True,'finite':True,
            'fullResolution':True,'fullVoltageLimit':full,'dVoltageLimit':dlim,
            'qReserveAtDLimit':float(np.sqrt(full**2-dlim**2)),
            'zeroCurrentSpeedBoundary':full/(p['PolePairs']*psi),
            'checks':checks,'events':events,'samples':samples,'windows':windows,
            'nativePowerWindows':power_windows,'powerCalculationFilterTimeConstant':tau,
            'voltageSensorOutputMeaning':'[Uab,Ubc,Uca], not phase-to-neutral voltage',
            'scope':__doc__}
    write(out/'summary.json',result)
    np.savez_compressed(out/'plot_data.npz',t=t,**{k:d[k] for k in keys+['Vcommand','Ufull','no_id0_equilibrium']})
    figures(t,d,out,full,dlim,events)
    print(json.dumps({'checks':checks,'events':{k:None if v is None else {x:v[x] for x in ['time','speed','Id','Iq','Iqref_actual','Ud','Uq','Iabs']} for k,v in events.items()}},indent=2))


def figures(t,d,out,full,dlim,events):
    rows=[('Скорость, рад/с',[('speed','ωm')]),
          ('Токи d, А',[('Id','Id'),('Idref_actual','Idref контура'),('Idreq','Idreq прежней ветки')]),
          ('Токи q, А',[('Iq','Iq'),('Iqref_actual','Iqref'),('Iq_request','Запрос q')]),
          ('Напряжение, В',[('Ud','Ud'),('Uq','Uq'),('Uq_limit','Лимит Uq'),('EMF','ωe Ψ')]),
          ('Мощность, кВт',[('P_terminal_kw','Расчётная электрическая, фильтр 1,67 мс'),('P_em_kw','Электромагнитная по dq')])]
    for name,lo,hi,title in [('overview',0,8,'Полный сохранённый профиль'),('transition',2.15,2.46,'Переход через границу напряжения')]:
        fig,axs=plt.subplots(len(rows),1,figsize=(13,13),sharex=True,layout='constrained')
        m=(t>=lo)&(t<=hi)
        for ax,(label,curves) in zip(axs,rows):
            for k,legend in curves:ax.plot(t[m],d[k][m],lw=.85,label=legend)
            ax.grid(alpha=.25);ax.set_ylabel(label);ax.legend(loc='best',fontsize=9,ncol=3)
        axs[3].axhline(full,ls=':',color='k',lw=.8)
        for k in ['qUpperSaturation','iqBecomesNegative','dPositiveSaturation']:
            ev=events[k]
            if ev and lo<ev['time']<hi:
                for ax in axs:ax.axvline(ev['time'],ls=':',color='grey',lw=.8)
        axs[-1].set_xlabel('Время, с');axs[-1].set_xlim(lo,hi)
        fig.suptitle(f'F06 · Idref = 0, запрос Iq = +300 А\n{title}; номинальная машина, обе оценки',fontsize=15)
        fig.savefig(out/f'quasistatic_{name}.png',dpi=135);plt.close(fig)
    fig,axs=plt.subplots(4,1,figsize=(13,11),sharex=True,layout='constrained');m=(t>=2.1)&(t<=2.46)
    for key,lab in [('Iqref_actual','Итоговый Iqref'),('Iq','Фактический Iq'),('Iq_voltLim_used','Расчётный лимит q'),('Iq_curLim','Токовый круг'),('Iq_feasible_id0_positive','Допустимый +Iq при Id=0')]:
        axs[0].plot(t[m],d[key][m],lw=1,label=lab)
    axs[0].set_ylabel('Ток q, А');axs[0].set_ylim(-620,500)
    for key,lab in [('Urequired_pair_id0','Нужно для фактической пары заданий'),('Ufull','Полный предел'),('Vcommand','Команда |U|'),('EMF','ωe Ψ')]:
        axs[1].plot(t[m],d[key][m],lw=1,label=lab)
    axs[1].set_ylabel('Напряжение, В')
    for key,lab in [('Idreq','Прежний Idreq, используемый кругом'),('Idref_actual','Действующий Idref'),('Id','Фактический Id')]:
        axs[2].plot(t[m],d[key][m],lw=1,label=lab)
    axs[2].set_ylabel('Ток d, А')
    for key,lab in [('integrator_d','Интегратор d'),('integrator_q','Интегратор q')]:
        axs[3].plot(t[m],d[key][m],lw=1,label=lab)
    axs[3].set_ylabel('Выход интегратора, В');axs[3].set_xlabel('Время, с')
    for ax in axs:ax.grid(alpha=.25);ax.legend(fontsize=9,ncol=2,loc='best');ax.set_xlim(2.1,2.46)
    fig.suptitle('F06 · согласованность бюджетов и фактического Idref\nРасчёт достижимости: истинные параметры, без di/dt',fontsize=15)
    fig.savefig(out/'quasistatic_budgets.png',dpi=135);plt.close(fig)


if __name__=='__main__':
    ap=ArgumentParser();ap.add_argument('root',type=Path);ap.add_argument('output',type=Path)
    args=ap.parse_args();args.output.mkdir(exist_ok=True,parents=True);analyse(args.root,args.output)
