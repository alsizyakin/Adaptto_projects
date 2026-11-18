"""Compare C/E on identical frozen-source scenarios; retain partial progress."""
from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from p0_analysis import assess, EXTRA
from f02_figures import read


def fingerprint():
    h=hashlib.sha256()
    for name in ('p0_ce_analysis.py','p0_analysis.py','f02_figures.py','baseline_comparison.py'):
        h.update(Path(__file__).with_name(name).read_bytes())
    return h.hexdigest()


def load_case(root, spec):
    tag=spec['id'];folder=root/tag
    s=json.loads((folder/'summary.json').read_text())[tag]
    t,d=read(folder,tag,s,spec['parameterMode']=='C',EXTRA)
    p=s['parameters'];d['Idref'],d['Iqref']=d['Iref_dq'].T
    d['de']=d['Id']-d['Idref'];d['qe']=d['Iq']-d['Iqref']
    for key in ('Psi','Lq'):
        d[key+'_pct']=100*d[key+'_used']/(p[key]*(1+p['delta'+key]))
    return s,t,d


def compare(root, out, pair_name, specs, analysis):
    e,c=specs
    se,te,de=load_case(root,e);sc,tc,dc=load_case(root,c)
    # Strong pair contract: same scenario, all controller/plant workspace
    # parameters and one frozen user source; only the two selectors differ.
    excluded={'id','parameterMode'}
    assert {k:v for k,v in e.items() if k not in excluded}=={k:v for k,v in c.items() if k not in excluded}
    assert se['parameters']==sc['parameters']
    assert se['userSourceSha256']==sc['userSourceSha256']
    assert se['parameterMode']=='E' and sc['parameterMode']=='C'
    np.testing.assert_array_equal(te,tc)
    signal_residuals={}
    signal_tolerances={'Iq_request':1e-7,'speed':1e-4}
    for key in ('Iq_request','speed'):
        # Imposed profiles are identical above. The variable-step physical
        # network can return slightly different measured speed samples;
        # use the same 1e-4 rad/s numerical tolerance as the scenario runner.
        signal_residuals[key]=float(np.max(abs(de[key]-dc[key])))
        np.testing.assert_allclose(de[key],dc[key],atol=signal_tolerances[key],rtol=0)
    result={'name':pair_name,'estimatedCase':e['id'],'constantCase':c['id'],
            'sameScenarioAndParameters':True,'sameCurrentMeasurementGrid':True,
            'comparisonSignalResiduals':signal_residuals,'comparisonSignalTolerances':signal_tolerances,
            'currentPeakReductionCvsE':analysis[e['id']]['maxMeasuredCurrent']-analysis[c['id']]['maxMeasuredCurrent'],
            'qProlongedCountE':analysis[e['id']]['tracking_q']['prolongedCount'],
            'qProlongedCountC':analysis[c['id']]['tracking_q']['prolongedCount']}
    # Full overview and a matched window containing the worst peak in either
    # mode; include any ongoing d saturation and its recovery.
    ae,ac=analysis[e['id']],analysis[c['id']]
    worst=ae if ae['maxMeasuredCurrent']>=ac['maxMeasuredCurrent'] else ac
    peak=worst['peakTime'];end=min(25,peak+.8)
    for case in (ae,ac):
        for key in ('dSaturationPositive','dSaturationNegative'):
            for event in case[key]['over20ms']:
                if event['start']<=peak<=event['end']:end=max(end,min(25,event['end']+.15))
    windows=[('overview',0.,25.),('transition',max(0.,peak-.08),end)]
    for suffix,start,end in windows:
        fig,axes=plt.subplots(6,2,figsize=(16,14),sharex='col',sharey='row',layout='constrained')
        for col,(spec,s,t,d,a) in enumerate(((e,se,te,de,ae),(c,sc,tc,dc,ac))):
            w=(t>=start)&(t<=end);x=t[w]
            lines=[ [('speed','ωm','-'),('Iq_request','Запрос q, А','--')],
                    [('Id','Id','-'),('Idref','Idref','--')],
                    [('Iq','Iq','-'),('Iqref','Iqref','--')],
                    [('imeas','|I|','-'),('iref','|Iref|','--')],
                    [('Ud','Ud','-'),('Uq','Uq','-'),('Uq_limit','Uqlim','--')],
                    [('Psi_pct','Ψ used / true','-'),('Lq_pct','Lq used / true','-')]]
            for row,curves in enumerate(lines):
                ax=axes[row,col]
                for key,label,style in curves:ax.plot(x,d[key][w],style,lw=.8,label=label)
                ax.grid(alpha=.25);ax.legend(fontsize=8,loc='best',ncol=2);ax.set_xlim(start,end)
            axes[3,col].axhline(1.05*s['parameters']['Is_max'],ls=':',color='k',lw=.8)
            axes[5,col].axhline(100,ls=':',color='k',lw=.8)
            mode='E: оценки Ψ/Lq' if spec['parameterMode']=='E' else 'C: постоянные Ψ/Lq'
            axes[0,col].set_title(f"{mode}; max |I| = {a['maxMeasuredCurrent']:.2f} А",fontsize=12)
            axes[-1,col].set_xlabel('Время, с')
        for row,label in enumerate(('рад/с; А','Id, А','Iq, А','Модуль тока, А','Напряжение, В','Параметр, %')):
            axes[row,0].set_ylabel(label)
        p=se['parameters'];fig.suptitle(f"P0 · {pair_name} · {suffix}\n"
            f"Одинаковый сценарий; ошибки машины Ld {p['deltaLd']:+.0%}, Lq {p['deltaLq']:+.0%}, Ψ {p['deltaPsi']:+.0%}",fontsize=13)
        fig.savefig(out/f'ce_{pair_name}_{suffix}.png',dpi=125,bbox_inches='tight',pad_inches=.1);plt.close(fig)
    return result


def main():
    ap=ArgumentParser();ap.add_argument('runs',type=Path);ap.add_argument('output',type=Path)
    ap.add_argument('--available',action='store_true');args=ap.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    specs=json.loads((args.runs/'cases.json').read_text());fp=fingerprint();results={};pending=[]
    for spec in specs:
        tag=spec['id'];summary=args.runs/tag/'summary.json'
        if not summary.exists():pending.append(tag);continue
        s=json.loads(summary.read_text())[tag]
        if 'parameterMode' not in s:pending.append(tag);continue
        cached=args.output/(tag+'.json')
        old=json.loads(cached.read_text()) if cached.exists() else {}
        if old.get('analysisFingerprint')==fp and old.get('matSha256')==s['matSha256']:
            a=old
        else:
            a=assess(args.runs,spec,args.output);a['analysisFingerprint']=fp
            cached.write_text(json.dumps(a,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
        results[tag]=a
    pairs=[]
    for name in ('sg2900_hold_nom','sg2900_hold_user','saved_user'):
        tags=['e_'+name,'c_'+name]
        if not all(t in results for t in tags):continue
        path=args.output/('pair_'+name+'.json')
        old=json.loads(path.read_text()) if path.exists() else {}
        mat_hashes=[results[t]['matSha256'] for t in tags]
        if old.get('analysisFingerprint')==fp and old.get('matHashes')==mat_hashes:
            pair=old
        else:
            pair=compare(args.runs,args.output,name,[next(s for s in specs if s['id']==t) for t in tags],results)
            pair.update(analysisFingerprint=fp,matHashes=mat_hashes)
            path.write_text(json.dumps(pair,ensure_ascii=False,indent=2)+'\n')
        pairs.append(pair)
    summary={'cases':list(results.values()),'pairs':pairs,'pending':pending,
             'sourceManifest':json.loads((args.runs/'source_manifest.json').read_text()),
             'analysisFingerprint':fp,'fixedParametersMeaning':'Nominal controller Psi/Lq; plant delta errors remain unchanged. Both selectors change together, so their individual effects are not isolated.'}
    (args.output/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    assert args.available or not pending,pending


if __name__=='__main__':main()
