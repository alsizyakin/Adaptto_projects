function probe_current_budget
m='budget_audit_source';
load_system(fullfile(pwd,'tmp/voltage_budget_mechanism_20261117',[m '.slx']));
c=onCleanup(@() close_system(m,0));
a=struct();
for n={'Gain15','Gain17','Gain18'}
 a.gains.(n{1})=get_param([m '/' n{1}],'Gain');
end
for n={'Manual Switch','Manual Switch1','Manual Switch2'}
 a.switches.(matlab.lang.makeValidName(n{1}))=get_param([m '/' n{1}],'CurrentSetting');
end
for n={'Constant17','Constant24','Constant22'}
 a.constants.(n{1})=get_param([m '/' n{1}],'Value');
end
w=get_param(m,'ModelWorkspace');
for n={'Ld','Lq','Psi','Rs','Is_max','VDC','mFW','mMaxCurrent','FocDiscrTime','deltaLd','deltaLq','deltaPsi','deltaRs'}
 a.workspace.(n{1})=w.getVariable(n{1});
end
j=jsonencode(a,PrettyPrint=true);
f=fopen('tmp/voltage_budget_mechanism_20261117/runtime_frozen_snapshot.json','w');fwrite(f,j);fclose(f);
disp(j);
end
