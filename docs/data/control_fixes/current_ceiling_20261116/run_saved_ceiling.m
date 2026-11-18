function run_saved_ceiling
root=char(java.io.File('tmp/current_ceiling_20261116').getCanonicalPath());
source=fullfile(root,'source_model.slx');
load_system(source);m='source_model';ws=get_param(m,'ModelWorkspace');
spec=struct('id','saved_slow','group','current_ceiling','label','Saved slow ramp, nominal C');
for key={'deltaLd','deltaLq','deltaPsi','deltaRs'}
 spec.(key{1})=ws.evalin(key{1});assert(spec.(key{1})==0);
end
sel=[str2double(get_param([m '/Manual Switch'],'CurrentSetting')) str2double(get_param([m '/Manual Switch2'],'CurrentSetting'))];
assert(all(sel==0));spec.parameterMode='C';
spec.ffGain=ws.evalin(get_param([m '/Constant24'],'Value'));
spec.ffEnabled=strcmp(get_param([m '/Manual Switch1'],'CurrentSetting'),'0');
assert(spec.ffGain==1 && spec.ffEnabled);
fprintf('Saved settings: C, all deltas zero, FF gain %.17g\n',spec.ffGain);
close_system(m,0);
names={'all','slow_ramp','hold230','ramp832','hold832','decel','hold50'};
lo=[0,.2,1.3,1.5,1.8,2,2.3];hi=[2.5,1.15,1.48,1.6,1.98,2.1,2.48];
for k=1:numel(names)
 spec.metricWindows(k)=struct('name',names{k},'from_s',lo(k),'to_s',hi(k));
end
run_qstest_case(root,source,spec);
end
