"""Stationary voltage feasibility of logged current commands, using true plant parameters.

This is not a transient voltage predictor: di/dt terms are deliberately absent.
Umin(Iq) minimizes steady |U| over unrestricted Id, so Umin>Umax is a
necessary impossibility test even before imposing the current circle.
"""
from argparse import ArgumentParser
import json
from pathlib import Path
import numpy as np
from p0_ce_analysis import load_case
from p0_analysis import events


def main():
    ap=ArgumentParser();ap.add_argument('runs',type=Path);ap.add_argument('output',type=Path);args=ap.parse_args()
    specs=json.loads((args.runs/'cases.json').read_text());results=[]
    for spec in specs:
        s,t,d=load_case(args.runs,spec);p=s['parameters']
        rs,ld,lq,psi=(p[k]*(1+p['delta'+k]) for k in ('Rs','Ld','Lq','Psi'))
        we=d['speed']*p['PolePairs'];idref=d['Idref'];iqref=d['Iqref']
        ud=rs*idref-we*lq*iqref;uq=rs*iqref+we*(psi+ld*idref);uss=np.hypot(ud,uq)
        full=p['mMaxCurrent']*d['Vdc_filt']/np.sqrt(3)
        a=rs**2+(we*ld)**2
        optimal_id=-(we*rs*(ld-lq)*iqref+we**2*ld*psi)/a
        umin=abs((rs**2+we**2*ld*lq)*iqref+rs*we*psi)/np.sqrt(a)
        recovered=np.hypot(rs*optimal_id-we*lq*iqref,rs*iqref+we*(psi+ld*optimal_id))
        np.testing.assert_allclose(umin,recovered,atol=1e-9,rtol=0)
        changes=np.r_[True,(abs(np.diff(d['Iq_request']))>1e-6)|(abs(np.diff(d['speed']))>1e-6)]
        last=np.maximum.accumulate(np.where(changes,t,0));settled=(t-last>=.05)&(t>=.05)
        excess=umin-full;k=int(np.argmax(np.where(settled,excess,-np.inf))) if settled.any() else int(np.argmax(excess))
        results.append({'id':spec['id'],'maxSteadyReferenceVoltage':float(uss.max()),
            'maxMinimumVoltageAtGivenIq':float(umin.max()),
            'referencePairOutsideVoltageCircle':events(t,uss>full+1e-6),
            'requestedIqImpossibleAtAnyId':events(t,umin>full+1e-6),
            'requestedIqImpossibleAfter50msSettled':events(t,settled&(umin>full+1e-6)),
            'worstSettledQFeasibilitySample':{'time':float(t[k]),'speed':float(d['speed'][k]),
                'Idref':float(idref[k]),'Iqref':float(iqref[k]),'minimumVoltage':float(umin[k]),
                'availableVoltage':float(full[k]),'unconstrainedOptimalId':float(optimal_id[k])}})
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps({'scope':__doc__,'cases':results},ensure_ascii=False,indent=2)+'\n')


if __name__=='__main__':main()
