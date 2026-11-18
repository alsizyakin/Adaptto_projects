"""Screen control requirements from imposed motion; does not retune a model.

The voltage-lag and first-order tracking bounds are engineering screening
approximations. Exact dq voltage and its Jacobian are evaluated separately.
All example tolerances/latencies are explicit inputs, not acceptance limits.
"""
from pathlib import Path
import argparse,hashlib,json,os
os.environ.setdefault('MPLCONFIGDIR','/tmp/coordination-matplotlib')
import numpy as np
from scipy.signal import TransferFunction, lsim
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


def dump(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n')


def slopes(t,y):
    t=np.asarray(t,dtype=float);y=np.asarray(y,dtype=float)
    assert t.size==y.size and t.size>1 and np.all(np.diff(t)>0)
    assert np.isfinite(t).all() and np.isfinite(y).all()
    s=np.diff(y)/np.diff(t)
    return dict(min=float(s.min()),max=float(s.max()),absoluteMax=float(abs(s).max()),
                segments=[dict(start=float(t[k]),end=float(t[k+1]),
                    valueStart=float(y[k]),valueEnd=float(y[k+1]),slope=float(v)) for k,v in enumerate(s)])


def profile_inventory(repo):
    out=[]
    for rel,label in [
        ('docs/data/control_fixes/p0_ce_20261114/inspection/configuration.json','saved_F06_P0'),
        ('docs/data/control_fixes/qs2_rates_20261115/baseline/configuration.json','saved_QS2')]:
        path=repo/rel;a=json.loads(path.read_text());p=a['speedProfile']
        out.append(dict(id=label,source=rel,sourceSha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                        speed=slopes(p['time'],p['speed']),iqRequest=None))
    for rel in ['docs/data/control_fixes/f06_sg2900_20261113/cases.json',
                'docs/data/control_fixes/f06_release450_20261113/cases.json']:
        path=repo/rel;seen=set()
        for c in json.loads(path.read_text()):
            if len(c.get('speedTime',[]))<2:continue
            key=tuple(c['speedTime'])+tuple(c['speedValues'])
            if key in seen:continue
            seen.add(key)
            iq=None
            if len(c.get('iqTime',[]))>1:iq=slopes(c['iqTime'],np.array(c['iqFraction'])*c['Is_max'])
            out.append(dict(id=c['id'],source=rel,sourceSha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                            speed=slopes(c['speedTime'],c['speedValues']),iqRequest=iq))
    return out


def steady_voltage(i,wm,p):
    d,q=np.asarray(i);we=p['polePairs']*wm
    return np.array([p['RsOhm']*d-we*p['LqH']*q,
                     p['RsOhm']*q+we*(p['psiWb']+p['LdH']*d)])


def voltage_jacobian(i,wm,p):
    u=steady_voltage(i,wm,p);norm=np.linalg.norm(u);assert norm>0
    d,q=i;we=p['polePairs']*wm
    current=np.array([[p['RsOhm'],-we*p['LqH']],[we*p['LdH'],p['RsOhm']]])
    speed=p['polePairs']*np.array([-p['LqH']*q,p['psiWb']+p['LdH']*d])
    return u@current/norm,float(u@speed/norm)


def check_jacobian(p):
    errors=[]
    for wm in [-450,-225,104,225,450,832]:
        for d,q in [(-300,100),(-200,-150),(0,300)]:
            i=np.array([d,q],dtype=float);g,gwm=voltage_jacobian(i,wm,p);h=1e-3
            fd=[]
            for j in range(2):
                offset=np.eye(2)[j]*h
                fd.append((np.linalg.norm(steady_voltage(i+offset,wm,p))-np.linalg.norm(steady_voltage(i-offset,wm,p)))/(2*h))
            fd.append((np.linalg.norm(steady_voltage(i,wm+h,p))-np.linalg.norm(steady_voltage(i,wm-h,p)))/(2*h))
            analytic=np.r_[g,gwm];errors.extend(abs(np.array(fd)-analytic).tolist())
    assert max(errors)<1e-7
    return dict(points=18,components=54,maxAbsoluteError=max(errors),centralDifferenceStep=1e-3)


def calculate(config,profiles):
    p=config['machine'];s=config['screening'];umax=p['mMaxCurrent']*p['VdcV']/np.sqrt(3);ufw=p['mFW']*p['VdcV']/np.sqrt(3)
    delta=umax-ufw;assert delta>0
    fw=[]
    for alpha in s['accelerationMagnitudesRadS2']:
        for share in [1,.5]:
            tau=share*delta/ufw*s['fwEvaluationSpeedRadS']/alpha
            fw.append(dict(accelerationMagnitudeRadS2=alpha,voltageReserveShare=share,
                           lagBudgetMs=1e3*tau,onePoleEquivalentHz=1/(2*np.pi*tau)))
    qrate=max(x['iqRequest']['absoluteMax'] for x in profiles if x['iqRequest'])
    lower=[dict(errorA=e,bandwidthRadS=qrate/e,bandwidthHz=qrate/e/(2*np.pi)) for e in s['illustrativeCurrentErrorsA']]
    delay=s['illustrativePureDelayS'];margin=s['phaseMarginDeg']
    upper=(np.pi/2-np.deg2rad(margin))/delay
    angle=[]
    for wm in s['angleEvaluationSpeedsRadS']:
        theta=np.deg2rad(s['illustrativeAngleErrorDeg']);we=p['polePairs']*wm
        angle.append(dict(speedRadS=wm,electricalFrequencyHz=we/(2*np.pi),
            delayMismatchBudgetUs=theta/we*1e6,
            constantSpeedPredictionAccelerationErrorDeg=np.rad2deg(.5*p['polePairs']*max(s['accelerationMagnitudesRadS2'])*(1/p['sampleHz'])**2)))
    # Independent time-domain check of the ideal PI speed-loop ramp formula.
    # T(s)=(2*zeta*wn*s+wn^2)/(s^2+2*zeta*wn*s+wn^2), B=0, no limits.
    zeta=.8;factor=np.exp(-zeta/np.sqrt(1-zeta*zeta)*np.arccos(zeta));speed=[]
    for fn in [2,5]:
        wn=2*np.pi*fn;alpha=1000.;t=np.linspace(0,1,20001)
        _,y,_=lsim(TransferFunction([2*zeta*wn,wn**2],[1,2*zeta*wn,wn**2]),U=alpha*t,T=t)
        numeric=float(np.max(alpha*t-y));predicted=factor*alpha/wn
        assert abs(numeric-predicted)<1e-4
        speed.append(dict(naturalFrequencyHz=fn,zeta=zeta,accelerationRadS2=alpha,
                          predictedPeakSpeedErrorRadS=predicted,numericPeakSpeedErrorRadS=numeric))
    return dict(scope=config['scope'],fullVoltageV=umax,fwTargetV=ufw,voltageReserveV=delta,
        relativeReserveToTarget=delta/ufw,fwLagScreening=fw,maxRawQRequestRateAPerS=qrate,
        qInductiveVoltageAtMaxRawRateV=p['LqH']*qrate,firstOrderCurrentLowerBounds=lower,
        delayLimitedCrossoverRadS=upper,delayLimitedCrossoverHz=upper/(2*np.pi),
        minimumRampErrorAtThisUpperBoundA=qrate/upper,
        candidateFirstOrderRampErrorA=qrate/s['candidateBandwidthRadS'],angleScreening=angle,
        jacobianCheck=check_jacobian(p),speedRampPeakFactor=factor,speedRampChecks=speed)


def plot(config,result,out):
    s=config['screening'];w=np.linspace(150,450,250);eps=result['relativeReserveToTarget']
    fig,axs=plt.subplots(1,2,figsize=(13,5.5),layout='constrained')
    for alpha in s['accelerationMagnitudesRadS2']:
        axs[0].plot(w,eps*w/alpha*1e3,label=f'|αm| = {alpha:g} рад/с²')
    axs[0].set(xlabel='Механическая скорость, рад/с',ylabel='Бюджет эффективного запаздывания, мс',
        title='ОП: весь запас 10,16 В отдан запаздыванию\nУпрощённая оценка τ ≤ (ΔU/Ufw)·ωm/|αm|')
    e=np.linspace(2,25,250);axs[1].plot(e,result['maxRawQRequestRateAPerS']/e/(2*np.pi),label='Нижняя оценка по рампе q')
    axs[1].axhline(result['delayLimitedCrossoverHz'],ls='--',color='red',label='Верхняя оценка: Td = 125 мкс, PM = 60°')
    axs[1].axhline(s['candidateBandwidthRadS']/(2*np.pi),ls=':',color='black',label='Кандидат ωb = 3000 рад/с')
    axs[1].set(xlabel='Иллюстративный допуск ошибки q, А',ylabel='Частота, Гц',
        title='Токовый контур: совместимость требований\nСырой запрос 52 500 А/с; допуски не утверждены')
    for ax in axs:ax.grid(alpha=.25);ax.legend(fontsize=8)
    fig.suptitle('Предварительные границы настройки, не результат нового прогона Simulink')
    fig.savefig(out/'coordination_screening.png',dpi=145);plt.close(fig)


if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--repo',type=Path,default=Path('.'))
    ap.add_argument('--config',type=Path,required=True);ap.add_argument('--out',type=Path,required=True);a=ap.parse_args()
    a.out.mkdir(parents=True,exist_ok=True);config=json.loads(a.config.read_text())
    profiles=profile_inventory(a.repo);result=calculate(config,profiles)
    dump(a.out/'profile_envelope.json',profiles);dump(a.out/'requirements.json',result);plot(config,result,a.out)
    for p in profiles:print(p['id'],p['speed']['min'],p['speed']['max'],None if p['iqRequest'] is None else p['iqRequest']['absoluteMax'])
    print('dq Jacobian check:',result['jacobianCheck'])
