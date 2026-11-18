function prepare_gain1
root=char(java.io.File('tmp/gain15_one_20261117').getCanonicalPath());
saved=fullfile(root,'source_saved.slx');source=fullfile(root,'source_gain1.slx');
assert(~isfile(source));copyfile(saved,source);load_system(source);m='source_gain1';ws=get_param(m,'ModelWorkspace');
P=struct('savedSourceSha256',fwl_sha256(saved),'savedGain15',get_param([m '/Gain15'],'Gain'), ...
 'newGain15','1','savedFFSwitch',get_param([m '/Manual Switch1'],'CurrentSetting'), ...
 'savedFFGain',get_param([m '/Constant24'],'Value'));
spec=struct('id','gain1_saved','group','gain15_one','label','Gain15=1, saved FF selection');
for key={'deltaLd','deltaLq','deltaPsi','deltaRs'}
 spec.(key{1})=ws.evalin(key{1});assert(spec.(key{1})==0);
end
sel=[str2double(get_param([m '/Manual Switch'],'CurrentSetting')) str2double(get_param([m '/Manual Switch2'],'CurrentSetting'))];
assert(all(sel==0));spec.parameterMode='C';
spec.ffGain=ws.evalin(get_param([m '/Constant24'],'Value'));
spec.ffEnabled=strcmp(get_param([m '/Manual Switch1'],'CurrentSetting'),'0');
set_param([m '/Gain15'],'Gain','1');
P.profileTime=get_param([m '/1-D Lookup' newline 'Table4'],'BreakpointsForDimension1');
P.profileSpeed=get_param([m '/1-D Lookup' newline 'Table4'],'Table');
P.UFW=ws.evalin('mFW*VDC/sqrt(3)');P.Umax=ws.evalin('mMaxCurrent*VDC/sqrt(3)');
P.dVoltageGain=get_param([m '/VectorBase/Gain1'],'Gain');
P.workspace=struct();v=whos(ws);
for j=1:numel(v),value=ws.getVariable(v(j).name);if isnumeric(value)||islogical(value),P.workspace.(v(j).name)=value;end,end
save_system(m,source);close_system(m,0);P.modifiedSourceSha256=fwl_sha256(source);
names={'all','slow_ramp','hold240','ramp832','hold832','decel','recovery','hold50'};
lo=[0,.2,1.3,1.5,1.8,2,2.1,2.3];hi=[2.5,1.15,1.48,1.6,1.98,2.1,2.2,2.48];
for j=1:numel(names),spec.metricWindows(j)=struct('name',names{j},'from_s',lo(j),'to_s',hi(j));end
spec.sampleTimes=[.85 .9 .95 1 1.05 1.1 1.15 1.3 1.5 1.55 1.6 1.8 1.98 2 2.01 2.02 2.03 2.04 2.05 2.06 2.07 2.08 2.09 2.10 2.11 2.12 2.15 2.2 2.4];
cases=spec;cases(2)=spec;cases(2).id='gain1_other_ff';cases(2).label='Gain15=1, opposite FF selection';cases(2).ffEnabled=~spec.ffEnabled;
P.cases=cases;
fid=fopen(fullfile(root,'preparation.json'),'w');fprintf(fid,'%s\n',jsonencode(P,PrettyPrint=true));fclose(fid);
fprintf('PREPARED: saved Gain15=%s, requested Gain15=1; saved FF switch=%s, enabled=%d, multiplier=%g\n',P.savedGain15,P.savedFFSwitch,spec.ffEnabled,spec.ffGain);
end
