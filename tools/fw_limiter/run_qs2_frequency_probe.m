function run_qs2_frequency_probe(runRoot,sourceModel,tag,bandwidth)
% Small multisine in the q reference; only scenario and PI parameter changes.
runRoot=char(java.io.File(runRoot).getCanonicalPath());
sourceModel=char(java.io.File(sourceModel).getCanonicalPath());
out=fullfile(runRoot,tag);if ~isfolder(out),mkdir(out);end
assert(~isfile(fullfile(out,['aug_' tag '.mat'])));
hash=fwl_sha256(sourceModel);source=fullfile(out,['source_' tag '.slx']);
copyfile(sourceModel,source);[~,m]=fileparts(source);load_system(source);
closeModel=onCleanup(@() close_system(m,0));ws=get_param(m,'ModelWorkspace');
ws.assignin('piBandwidth',bandwidth);
frequencies=[20 50 100 200 400 700 1000 1500 2000];
tt=(0:1/24000:6)';yy=40+sum(.3*sin(2*pi*tt*frequencies+(0:8)*.731),2);
probe=struct('time',tt,'signals',struct('values',yy,'dimensions',1));
ws.assignin('qs2_probe',probe);
bp=[m '/Constant22'];pos=get_param(bp,'Position');
delete_line(m,'Constant22/1','lim/2');delete_block(bp);
add_block('simulink/Sources/From Workspace',bp,'VariableName','qs2_probe', ...
    'SampleTime','0','Interpolate','on','Position',pos);
add_line(m,'Constant22/1','lim/2');
set_param([m '/1-D Lookup Table4'],'BreakpointsForDimension1','[0 .3 1.9 2 3.9 4 6]', ...
    'Table','[0 104 104 2900*2*pi/60 2900*2*pi/60 450 450]');
set_param(m,'StopTime','6');save_system(m);clear closeModel;
manifest=struct('sourceSha256',hash,'frequenciesHz',frequencies,'amplitudePerToneA',.3, ...
    'biasA',40,'bandwidthRadS',bandwidth,'duration',6,'windows',[.8 1.8;2.8 3.8;4.8 5.8], ...
    'note','Current command and speed scenario only; embedded control logic unchanged.');
fid=fopen(fullfile(out,'probe.json'),'w');assert(fid>=0);
fprintf(fid,'%s\n',jsonencode(manifest,PrettyPrint=true));fclose(fid);
run_aug(tag,6,struct(),cell(0,3),1,out,source);
assert(strcmp(hash,fwl_sha256(sourceModel)));
end
