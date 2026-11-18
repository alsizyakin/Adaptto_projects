from pathlib import Path
import json,hashlib,zipfile,xml.etree.ElementTree as ET
import numpy as np
from scipy.io import loadmat
root=Path('tmp/gain15_one_kpsi25_20261117');old=Path('docs/data/control_fixes/gain15_one_20261117')
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def script_hashes(p):
 with zipfile.ZipFile(p) as z:
  return sorted(hashlib.sha256((e.text or '').encode()).hexdigest() for n in z.namelist() if n.endswith('.xml') for e in ET.fromstring(z.read(n)).iter('P') if e.get('Name')=='script')
base_scripts=script_hashes(root/'source_kpsi125.slx')
assert base_scripts==script_hashes(root/'source_kpsi25.slx')
before=json.loads((root/'root_models_before.json').read_text())
unchanged={k:sha(Path(k))==v for k,v in before.items()};assert all(unchanged.values())
res={'rootModelsUnchanged':unchanged,'MATLABFunctionScriptsUnchanged':True,'sourceSha256':sha(root/'source_kpsi25.slx'),'pairs':[]}
for oldname,newname in [('gain1_saved','gain1_k25_ffoff'),('gain1_other_ff','gain1_k25_ffon')]:
 cfgold=json.loads((old/oldname/'configuration.json').read_text());cfgnew=json.loads((root/newname/'configuration.json').read_text())
 assert cfgold.pop('Kpsi')=='125';assert cfgnew.pop('Kpsi')=='25';assert cfgold==cfgnew
 a=json.loads((root/newname/'summary.json').read_text());assert a['completed'] and a['finite'] and a['finalTime']==2.5 and all(a['invariants'].values())
 assert script_hashes(root/newname/('qst_'+newname+'.slx'))==base_scripts
 pair={'oldId':oldname,'newId':newname,'onlyKpsiDiffers':True}
 for k,folder in [('125',old/oldname),('25',root/newname)]:
  s=json.loads((folder/'summary.json').read_text());w=s['windows'];
  v={'peak':w['all']['atPeakCurrent'],'saturation':s['saturation'],'tracking':s['tracking'],'windows':{}}
  for wn in ['slow_ramp','hold240','ramp832','hold832','decel','recovery','hold50']:
   v['windows'][wn]={key:w[wn][key] for key in ['Id','Iq','Idref','Iqref','Iabs_physical','error_d','error_q','error_d_physical','error_q_physical','Uabs','trim','psi_cmd','e_norm']}
  c=loadmat(folder/'curves.mat',simplify_cells=True);t=c['t'];tr=c['traces'];
  v['early_bins']={}
  for left,right in [(1.53,1.54),(1.535,1.54025),(1.54,1.55),(1.58,1.59)]:
   mask=(t>=left)&(t<right)
   v['early_bins'][f'{left}..{right}']={n:{'min':float(np.min(tr[n]['min'][mask])),'max':float(np.max(tr[n]['max'][mask]))} for n in ['Idref','Iqref','error_d','error_q','Uabs_raw','e_norm']}
  pair[k]=v
 res['pairs'].append(pair)
(root/'comparison.json').write_text(json.dumps(res,ensure_ascii=False,indent=2)+'\n')
for p in res['pairs']:
 print(p['newId'])
 for k in ['125','25']:
  v=p[k];a=v['peak'];w=v['windows']['hold832']
  print('K',k,'peak',a['Iabs_physical'],'at',a['time_s'],'physical dq',(a['Id_physical'],a['Iq_physical']),'refs',(a['Idref'],a['Iqref']))
  print('hold832 dq/ref',*[w[n]['mean'] for n in ['Id','Idref','Iq','Iqref']],'physical RMS errors',*[w[n]['rms'] for n in ['error_d_physical','error_q_physical']])
  print('sat',v['saturation']['d_negative']['intervals_ge_1ms'],v['saturation']['q_negative']['intervals_ge_1ms'])
