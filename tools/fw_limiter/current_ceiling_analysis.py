#!/usr/bin/env python3
"""Saved slow-ramp diagnosis: compare native simulation with static dq equations."""
from pathlib import Path
import json, hashlib, shutil
from zipfile import ZipFile
from lxml import etree as E
import numpy as np
from scipy.io import loadmat
from scipy.optimize import brentq
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path('tmp/current_ceiling_20261116')
OUT=Path('docs/data/control_fixes/current_ceiling_20261116')
IMG=Path('docs/img/control_fixes/current_ceiling_20261116')
OUT.mkdir(parents=True,exist_ok=True);IMG.mkdir(parents=True,exist_ok=True)
a=json.loads((ROOT/'saved_slow/summary.json').read_text());p=a['parameters']
assert a['completed'] and a['finite'] and all(a['invariants'].values())
assert all(p[k]==0 for k in ['deltaLd','deltaLq','deltaPsi','deltaRs'])
with ZipFile(ROOT/'source_model.slx') as z:
 x=E.fromstring(z.read('simulink/systems/system_root.xml'));k=float(x.xpath('.//Block[@SID="2658"]/P[@Name="Gain"]')[0].text)
assert k==.95
U=p['mFW']*p['VDC']/np.sqrt(3);Ld=p['Ld'];Lq=p['Lq'];R=p['Rs'];psi=p['Psi'];Imax=p['Is_max'];pp=p['PolePairs'];qcmd=300.
def volts(w,d,q):return np.hypot(R*d-w*Lq*q,R*q+w*(psi+Ld*d))
def id_for(w,q):
 A=R*R+(w*Ld)**2;B=-2*R*w*Lq*q+2*w*Ld*(R*q+w*psi);C=(w*Lq*q)**2+(R*q+w*psi)**2-U*U
 disc=B*B-4*A*C
 return np.minimum(0,(-B+np.sqrt(np.maximum(disc,0)))/(2*A))
def static(wm):
 w=pp*np.asarray(wm);q=np.minimum(qcmd,k*U/(np.maximum(w,1e-12)*Lq));d=id_for(w,q);return d,q,np.hypot(d,q)
wm_edge=k*U/(pp*Lq*qcmd);d_edge=float(id_for(pp*wm_edge,qcmd));I_edge=float(np.hypot(d_edge,qcmd))
d_circle=-np.sqrt(Imax**2-qcmd**2);wm_circle=brentq(lambda wm:volts(pp*wm,d_circle,qcmd)-U,200,300)
d230=float(id_for(pp*230,qcmd));cur230=np.hypot(d230,qcmd)
mat=loadmat(ROOT/'saved_slow/curves.mat',simplify_cells=True);t=mat['t'];tr=mat['traces']
def y(n,stat='mean'):return np.asarray(tr[n][stat])
sel=(t>=.2)&(t<=1.4);wm=y('speed')[sel];wmgrid=np.linspace(104,230,1500);ds,qs,Is=static(wmgrid)
plt.rcParams.update({'font.size':10})
fig,axs=plt.subplots(2,2,figsize=(14,9));ax=axs.ravel()
ax[0].plot(wm,y('Iabs_physical')[sel],label='Модель: физический ток',color='#1c6eaa',lw=2)
ax[0].plot(wmgrid,Is,'--',label='Статические dq-уравнения',color='#e17c24',lw=1.6)
ax[0].axhline(Imax,color='k',ls=':',label='Is,max = 420 А')
ax[0].set(ylabel='Модуль тока, А',ylim=(290,425),title='Рост тока заканчивается до токового круга')
ax[1].plot(wm,y('Iq_curLim')[sel],label='Ограничение токовым кругом',color='#198754')
ax[1].plot(wm,k*y('Iq_voltLim')[sel],label='Напряженческая ветвь после Gain15',color='#c43434')
ax[1].plot(wm,y('Iqref')[sel],label='Окончательный Iqref',color='k',lw=2)
ax[1].axhline(qcmd,color='.5',ls=':',label='Внешний запрос 300 А')
ax[1].axvline(wm_edge,color='.5',ls='--');ax[1].set(ylabel='Iq и его пределы, А',ylim=(285,435),title=f'Gain15 начинает ограничивать при {wm_edge:.2f} рад/с')
ax[2].plot(wm,y('Id_physical')[sel],label='Id модели',color='#1c6eaa',lw=2)
ax[2].plot(wmgrid,ds,'--',label='Id из статических уравнений',color='#e17c24')
ax[2].plot(wm,y('Idref')[sel],':',label='Idref',color='k')
ax[2].set(ylabel='Id, А',title='Статическая траектория объясняет наблюдение')
theta=np.linspace(0,2*np.pi,1600);w=pp*230;M=np.array([[R,-w*Lq],[w*Ld,R]])
ell=np.linalg.solve(M,np.vstack([U*np.cos(theta),U*np.sin(theta)-w*psi]))
xd=np.linspace(-340,-200,600)
ax[3].plot(xd,np.sqrt(Imax**2-xd**2),color='#198754',label='Круг 420 А')
ax[3].plot(ell[0],ell[1],color='#c43434',label='|U| = UFW при 230 рад/с')
D,Q,_=static(230)
ax[3].scatter([D],[Q],color='#1c6eaa',s=55,label=f'Gain15=0,95: Iq={float(Q):.2f} А')
ax[3].scatter([d230],[qcmd],color='#e17c24',marker='x',s=80,label='Достижимые 300 А; |I|=410,81 А')
ax[3].axhline(qcmd,color='.5',ls=':');ax[3].set(xlim=(-340,-200),ylim=(270,340),xlabel='Id, А',ylabel='Iq, А',title='При 230 рад/с ограничение преждевременно')
for z in ax[:3]:z.set_xlabel('Механическая скорость, рад/с');z.set_xlim(104,231)
for z in ax:z.grid(alpha=.25);z.legend(fontsize=8,loc='best')
fig.suptitle('Номинальная машина, C, FF = 1: причина пика ниже 420 А',fontsize=15)
fig.text(.5,.014,'Один контрольный прогон сохранённого профиля. Статика учитывает Rs; ветвь Gain15 не изменялась. Линии модели: бины 0,25 мс.',ha='center',fontsize=9)
fig.tight_layout(rect=(0,.04,1,.95));fig.savefig(IMG/'gain15_current_ceiling.png',dpi=150);plt.close(fig)
for name in ['source_model.slx','root_models_before.json','independent_static_audit.json','independent_static_audit.md','run_saved_ceiling.m']:
 if (ROOT/name).exists():shutil.copy2(ROOT/name,OUT/name)
(OUT/'saved_slow').mkdir(exist_ok=True)
for name in ['summary.json','configuration.json','scenario.json','curves.mat']:shutil.copy2(ROOT/'saved_slow'/name,OUT/'saved_slow'/name)
sha=lambda x:hashlib.sha256(x.read_bytes()).hexdigest()
initial=json.loads((ROOT/'root_models_before.json').read_text());assert all(sha(Path(n))==h for n,h in initial.items())
res={'sourceSha256':sha(ROOT/'source_model.slx'),'rootModelsUnchanged':True,'gain15':k,'UFW_V':U,'static_q_limit_onset':{'speed_rad_s':wm_edge,'Id_A':d_edge,'Iq_A':qcmd,'I_A':I_edge,'Iq_circle_A':float(np.sqrt(Imax**2-d_edge**2))},'static_230_current_controller':{'Id_A':float(D),'Iq_A':float(Q),'I_A':float(np.hypot(D,Q))},'static_230_q300':{'Id_A':d230,'Iq_A':qcmd,'I_A':float(cur230)},'q300_circle_intersection':{'speed_rad_s':wm_circle,'Id_A':float(d_circle),'Iq_A':qcmd,'I_A':Imax,'gain15_threshold':qcmd*pp*wm_circle*Lq/U},'native_slow_ramp_peak':a['windows']['slow_ramp']['atPeakCurrent'],'native_hold230':a['windows']['hold230'],'native_global_Ipeak_A':a['nativePeakCurrent'],'newSimulations':1,'controllerLogicEdited':False,'note':'Static alternative q=300 is an algebraic feasibility calculation, not a Gain15=1 simulation.'}
(OUT/'diagnosis.json').write_text(json.dumps(res,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({k:v for k,v in res.items() if k not in ['native_slow_ramp_peak','native_hold230']},ensure_ascii=False,indent=2))
print('native slow peak',a['windows']['slow_ramp']['atPeakCurrent'])
