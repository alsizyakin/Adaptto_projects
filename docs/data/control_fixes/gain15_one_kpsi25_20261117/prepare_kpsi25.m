function prepare_kpsi25
root=char(java.io.File('tmp/gain15_one_kpsi25_20261117').getCanonicalPath());
saved=fullfile(root,'source_kpsi125.slx');source=fullfile(root,'source_kpsi25.slx');
assert(~isfile(source));copyfile(saved,source);load_system(source);m='source_kpsi25';
P=jsondecode(fileread(fullfile(root,'previous_preparation.json')));
P.parentSourceSha256=fwl_sha256(saved);P.parentKpsi=get_param([m '/Constant17'],'Value');
assert(strcmp(P.parentKpsi,'125'));assert(strcmp(get_param([m '/Gain15'],'Gain'),'1'));
set_param([m '/Constant17'],'Value','25');P.newKpsi=get_param([m '/Constant17'],'Value');
save_system(m,source);close_system(m,0);P.modifiedSourceSha256=fwl_sha256(source);
P.cases(1).id='gain1_k25_ffoff';P.cases(1).label='Gain15=1, Kpsi=25, FF disabled';
P.cases(2).id='gain1_k25_ffon';P.cases(2).label='Gain15=1, Kpsi=25, FF enabled at multiplier 1';
for j=1:numel(P.cases),P.cases(j).group='gain15_one_kpsi25';end
assert(~P.cases(1).ffEnabled && P.cases(2).ffEnabled);
fid=fopen(fullfile(root,'preparation.json'),'w');fprintf(fid,'%s\n',jsonencode(P,PrettyPrint=true));fclose(fid);
fprintf('PREPARED Kpsi=%s from %s, Gain15=1; SHA=%s\n',P.newKpsi,P.parentKpsi,P.modifiedSourceSha256);
end
