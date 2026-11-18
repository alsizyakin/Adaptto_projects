import json, math
from pathlib import Path
import numpy as np
from scipy.optimize import minimize

R=.02; Ld=.00031; Lq=.000305; psi=.1024
U=.95*440/math.sqrt(3); Udlim=.98*.99*440/math.sqrt(3); I=420.

def interval(q,w,dmin=-420):
    if abs(q)>I: return None
    ic=math.sqrt(max(0,I*I-q*q))
    lo=max(dmin,-ic); hi=min(0.,ic)
    a=R*R+(w*Ld)**2
    b=R*w*(Ld-Lq)*q+w*w*Ld*psi
    c=(w*Lq*q)**2+(R*q+w*psi)**2-U*U
    disc=b*b-a*c
    if disc<0: return None
    radius=math.sqrt(disc)/a; center=-b/a
    lo=max(lo,center-radius,(-Udlim+w*Lq*q)/R)
    hi=min(hi,center+radius,(Udlim+w*Lq*q)/R)
    return (lo,hi) if lo<=hi else None

def solve(qreq,wm,dmin=-420,n=20):
    w=wm*11; qreq=max(-I,min(I,qreq))
    sl=interval(qreq,w,dmin)
    if sl:return {'q':qreq,'d':sl[1],'status':'requested_q_feasible','interval':sl}
    sl0=interval(0,w,dmin)
    if not sl0:return {'status':'zero_q_infeasible'}
    low=0.;high=abs(qreq);sgn=math.copysign(1,qreq)
    for _ in range(n):
      mid=(low+high)/2
      if interval(sgn*mid,w,dmin):low=mid
      else:high=mid
    q=sgn*low;sl=interval(q,w,dmin)
    return {'q':q,'d':sl[1],'status':'q_limited','interval':sl,'q_resolution':abs(qreq)/2**n}

def voltage(d,q,w):
    return [R*d-w*Lq*q,R*q+w*(psi+Ld*d)]
rows=[]
for wm in [0,104,240,270,473,832,-240,-832]:
 for qreq in [300,-300,0]:
    x=solve(qreq,wm); x.update(wm=wm,qreq=qreq)
    if 'q'in x:
      d,q=x['d'],x['q'];u=voltage(d,q,11*wm)
      x.update(Ud=u[0],Uq=u[1],Uabs=math.hypot(*u),Iabs=math.hypot(d,q))
      assert x['Uabs']<=U+1e-7 and x['Iabs']<=I+1e-7 and abs(u[0])<=Udlim+1e-7
      assert -420-1e-7<=d<=1e-7
    rows.append(x)
# Independent 2D constrained maximum q for representative speeds / directions.
checks=[]
for wm in [240,270,832,-832]:
 for sign in [1,-1]:
  w=11*wm
  def normmargin(x):return (U*U-sum(a*a for a in voltage(*x,w)))/(U*U)
  def cmargin(x):return 1-np.dot(x,x)/(I*I)
  def dmargin(x):return (Udlim-abs(voltage(*x,w)[0]))/Udlim
  opt=minimize(lambda x:-sign*x[1]/I,[-300,sign*100],method='SLSQP',bounds=[(-I,0),(-I,I)],constraints=[{'type':'ineq','fun':f} for f in [normmargin,cmargin,dmargin]],options={'ftol':1e-12,'maxiter':300})
  sol=solve(sign*I,wm,n=24)
  assert opt.success
  err=abs(opt.x[1]-sol['q'])
  assert err<1e-3,err
  checks.append(dict(wm=wm,sign=sign,independent_d=float(opt.x[0]),independent_q=float(opt.x[1]),algorithm_q=sol['q'],abs_error_q=err))
# Example with a realistic form of demagnetization bound: Id>=-300.
w0=math.sqrt(U*U-(R*300)**2)/(psi-Ld*300)
wm=(w0/11)+.01
q_feasible=[float(q) for q in np.linspace(-5,5,10001) if interval(float(q),wm*11,-300)]
edge={'dmin':-300,'wm':wm,'zero_q_slice':interval(0,wm*11,-300),'negative_q_projection_approx':[min(q_feasible),max(q_feasible)] if q_feasible else None,'requested_zero_result':solve(0,wm,-300)}
assert edge['zero_q_slice'] is None and q_feasible and max(q_feasible)<0
out={'parameters':dict(R=R,Ld=Ld,Lq=Lq,psi=psi,U=U,Udlim=Udlim,I=I),'cases':rows,'independent_optimization_checks':checks,'zero_q_infeasible_but_negative_q_exists':edge,'scope':'Static algebraic verification only; no Simulink simulation or model modification'}
Path('tmp/fw_coordination_20261117/geometry_audit.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'cases':len(rows),'independent_checks':len(checks),'max_q_error':max(r['abs_error_q'] for r in checks),'edge_case':edge},ensure_ascii=False))
