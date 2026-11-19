"""Settled T3 points and signed steady-state dq capability for the simulated machine."""
import json
from pathlib import Path

import numpy as np
from scipy.io import loadmat
from scipy.optimize import brentq

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[3] / "tmp/qs_validation_20261119"
MACHINE = np.array([.1024,.000310,.000305,.020])
IS_MAX = 420.


def max_q(w, sign, params, budget):
    psi, ld, lq, rs = params
    we = 11.*w
    def voltage_error(amplitude):
        q = sign*amplitude
        radius = np.sqrt(max(0., IS_MAX**2 - q*q))
        # Minimize (R*d - omega*Lq*q)^2 + (R*q + omega*(psi+Ld*d))^2 at fixed q.
        d_min = -(rs*(-we*lq*q) + we*ld*(rs*q+we*psi))/(rs**2+(we*ld)**2)
        d = np.clip(d_min,-radius,radius)
        return np.hypot(rs*d-we*lq*q, rs*q+we*(psi+ld*d)) - budget
    # The T3 cases include q=0 in the feasible interval.
    assert voltage_error(0.) <= 0.
    return float(sign*(IS_MAX if voltage_error(IS_MAX)<=0. else brentq(voltage_error,0.,IS_MAX)))


def main():
    cases = json.loads((WORK/'manifest.json').read_text())
    summary = {}
    for c in cases:
        if not c['profile'].startswith('T3_w') or c['fault'] not in ('nom','saved') or c['mode']!='cc':
            continue
        path = WORK/'results'/(c['id']+'.mat')
        if not path.exists():
            continue
        d = loadmat(path,simplify_cells=True,variable_names=['t','w','id','iq','idref','iqref','torque','qext'])
        w = c['speed_v'][-1]
        params = MACHINE*(1+np.array(c['errors']))
        caps = {str(f):[max_q(w,s,params,c['vdc']*f/np.sqrt(3)) for s in (-1,1)] for f in (.95,.98)}
        holds = []
        for k in range(len(c['q_t'])-1):
            q = c['q_v'][k]
            if q!=c['q_v'][k+1] or c['q_t'][k+1]-c['q_t'][k]<.2:
                continue
            end = c['q_t'][k+1]
            s = (d['t']>=end-.020)&(d['t']<end)
            hold = {'end_s':end,'external_A':q}
            hold.update({n:float(np.mean(d[n][s])) for n in ('w','idref','id','iqref','iq','torque')})
            holds.append(hold)
        summary[c['id']] = {'static_negative_positive_q_A':caps,'plateau_final_20ms_means':holds}
    (HERE/'steady_limits.json').write_text(json.dumps(summary,indent=1,allow_nan=False)+'\n')
    print('T3 plateau cases:',len(summary))


if __name__=='__main__':
    main()
