"""Compare independent Psi/Lq selections with the existing C/E reference runs."""
from argparse import ArgumentParser
from pathlib import Path
import hashlib
import json
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from p0_analysis import assess, parameter_sources
from p0_ce_analysis import load_case


MODES = ('E', 'PsiE_LqC', 'PsiC_LqE', 'C')
PREFIXES = ('e', 'psie_lqc', 'psic_lqe', 'c')
LABELS = ('Ψ оценка; Lq оценка', 'Ψ оценка; Lq постоянная',
          'Ψ постоянная; Lq оценка', 'Ψ постоянная; Lq постоянная')


def fingerprint():
    h=hashlib.sha256()
    for name in ('p0_split_analysis.py','p0_analysis.py','p0_ce_analysis.py',
                 'f02_figures.py','baseline_comparison.py'):
        h.update(Path(__file__).with_name(name).read_bytes())
    return h.hexdigest()


def write(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n')


def compare(root,reference,out,scenario,specs,oldspecs,analyses,oldanalyses):
    records=[]
    for mode,prefix,label in zip(MODES,PREFIXES,LABELS):
        base=reference if mode in ('E','C') else root
        source_specs=oldspecs if mode in ('E','C') else specs
        source_analyses=oldanalyses if mode in ('E','C') else analyses
        tag=prefix+'_'+scenario
        spec=next(x for x in source_specs if x['id']==tag)
        a=source_analyses[tag];s,t,d=load_case(base,spec)
        for key,source in parameter_sources(mode).items():
            expected=d[key+'_est'] if source=='E' else s['parameters'][key]
            np.testing.assert_allclose(d[key+'_used'],expected,atol=1e-12,rtol=0)
        records.append((mode,label,spec,a,s,t,d))
    _,_,base_spec,_,base_s,base_t,base_d=records[0]
    inputs={};examples=[]
    exclude={'id','parameterMode'}
    for mode,_,spec,a,s,t,d in records:
        assert {k:v for k,v in spec.items() if k not in exclude}=={k:v for k,v in base_spec.items() if k not in exclude}
        assert s['parameters']==base_s['parameters']
        assert s['userSourceSha256']==base_s['userSourceSha256']
        np.testing.assert_array_equal(t,base_t)
        residual={}
        for key,tolerance in (('Iq_request',1e-7),('speed',1e-4)):
            residual[key]=float(np.max(abs(d[key]-base_d[key])))
            np.testing.assert_allclose(d[key],base_d[key],atol=tolerance,rtol=0)
        inputs[mode]=residual
        samples=[]
        for moment in (1.25,1.28,1.3,1.3055,1.35,6.999,7.01,8.5,16.0125,23.0155):
            k=int(np.argmin(abs(t-moment)))
            keys=('speed','Iq_request','Idref','Iqref','Id','Iq','imeas','Ud','Uq','Uq_limit',
                  'Psi_used','Lq_used','Psi_d_ff','Psi_trim','Vabs_f','Vs_max','integrator_d','integrator_q')
            samples.append({'time':float(t[k]),**{key:float(d[key][k]) for key in keys}})
        examples.append({'mode':mode,'id':spec['id'],'samples':samples})
    worst=max(records,key=lambda r:r[3]['maxMeasuredCurrent'])
    peak=worst[3]['peakTime'];end=min(25,peak+.8)
    for _,_,_,a,_,_,_ in records:
        for key in ('dSaturationPositive','dSaturationNegative'):
            for event in a[key]['over20ms']:
                if event['start']<=peak<=event['end']:
                    end=max(end,min(25,event['end']+.15))
    for suffix,start,stop in (('overview',0,25),('transition',max(0,peak-.08),end)):
        fig,axes=plt.subplots(6,4,figsize=(24,14),sharex='col',sharey='row',layout='constrained')
        lines=[(('speed','ωm','-'),('Iq_request','Запрос q','--')),
               (('Id','Id','-'),('Idref','Idref','--')),
               (('Iq','Iq','-'),('Iqref','Iqref','--')),
               (('imeas','|I|','-'),('iref','|Iref|','--')),
               (('Ud','Ud','-'),('Uq','Uq','-'),('Uq_limit','Uqlim','--')),
               (('Psi_pct','Ψ used / true','-'),('Lq_pct','Lq used / true','-'))]
        for col,(mode,label,spec,a,s,t,d) in enumerate(records):
            w=(t>=start)&(t<=stop)
            for row,curves in enumerate(lines):
                ax=axes[row,col]
                for key,legend,style in curves:ax.plot(t[w],d[key][w],style,lw=.8,label=legend)
                ax.set_xlim(start,stop);ax.grid(alpha=.25);ax.legend(fontsize=8,loc='best',ncol=2)
            axes[0,col].set_title(f"{label}\nПик за прогон {a['maxMeasuredCurrent']:.2f} А",fontsize=11)
            axes[3,col].axhline(1.05*s['parameters']['Is_max'],ls=':',color='k',lw=.8)
            axes[5,col].axhline(100,ls=':',color='k',lw=.8)
            axes[-1,col].set_xlabel('Время, с')
        for row,label in enumerate(('рад/с; А','Id, А','Iq, А','Модуль тока, А','Напряжение, В','Параметр, %')):
            axes[row,0].set_ylabel(label)
        fig.suptitle(f'P0 · раздельное использование оценок · {scenario} · {suffix}\n'
                     'Одна исходная модель; ошибки машины Ld +5%, Lq +20%, Ψ +10%',fontsize=14)
        fig.savefig(out/f'split_{scenario}_{suffix}.png',dpi=120,bbox_inches='tight',pad_inches=.1)
        plt.close(fig)
    result={'scenario':scenario,'sameSourceScenarioParametersAndCurrentTimeGrid':True,
            'inputResidualsVersusE':inputs,'inputTolerances':{'Iq_request':1e-7,'speed':1e-4},
            'cases':[{'mode':r[0],'id':r[2]['id'],'label':r[1],
                      **{key:r[3][key] for key in ('maxMeasuredCurrent','maxReferenceCurrent','peakTime','peakSpeed',
                         'regressionPass','tracking_d','tracking_q','maxDErrorAfter50msSettled','maxQErrorAfter50msSettled',
                         'dSaturationPositive','dSaturationNegative','parameterRanges','matSha256')}} for r in records]}
    write(out/f'samples_{scenario}.json',examples)
    write(out/f'comparison_{scenario}.json',result)
    return result


def main():
    ap=ArgumentParser();ap.add_argument('runs',type=Path);ap.add_argument('reference',type=Path)
    ap.add_argument('output',type=Path);args=ap.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    specs=json.loads((args.runs/'cases.json').read_text())
    oldspecs=json.loads((args.reference/'cases.json').read_text())
    old=json.loads((args.reference/'analysis/summary.json').read_text())
    oldanalyses={c['id']:c for c in old['cases']};analyses={};fp=fingerprint()
    for spec in specs:
        tag=spec['id'];s=json.loads((args.runs/tag/'summary.json').read_text())[tag]
        assert s['parameterMode']==spec['parameterMode']
        cached=args.output/(tag+'.json');a=json.loads(cached.read_text()) if cached.exists() else {}
        if a.get('analysisFingerprint')!=fp or a.get('matSha256')!=s['matSha256']:
            a=assess(args.runs,spec,args.output);a['analysisFingerprint']=fp;write(cached,a)
        analyses[tag]=a
    comparisons=[compare(args.runs,args.reference,args.output,name,specs,oldspecs,analyses,oldanalyses)
                 for name in ('sg2900_hold_user','saved_user')]
    write(args.output/'summary.json',{'cases':list(analyses.values()),'comparisons':comparisons,
          'analysisFingerprint':fp,'sourceManifest':json.loads((args.runs/'source_manifest.json').read_text()),
          'referenceAnalysisPath':str(args.reference/'analysis/summary.json'),
          'scope':'Only parameter selection changed; estimator algorithms continue running. Constants are nominal, plant errors remain present.'})


if __name__=='__main__':main()
