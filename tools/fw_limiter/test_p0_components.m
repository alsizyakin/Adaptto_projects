function A = test_p0_components(sourceModel, outputDir)
% Boundary tests on actual extracted functions and copied reference blocks.
% Run after inspect_p0_model; source control logic is never edited or saved.
source=char(java.io.File(sourceModel).getCanonicalPath());
out=char(java.io.File(outputDir).getCanonicalPath());
if ~isfolder(out),mkdir(out);end
oldpwd=pwd; restore=onCleanup(@() cd(oldpwd)); %#ok<NASGU>
cache=fullfile(out,'cache');if ~isfolder(cache),mkdir(cache);end
oldcfg=Simulink.fileGenControl('getConfig');
restoreCfg=onCleanup(@() Simulink.fileGenControl('setConfig','config',oldcfg)); %#ok<NASGU>
Simulink.fileGenControl('set','CacheFolder',cache,'CodeGenFolder',cache,'createDir',true);
cd(cache);
audit_f06_components(source,out);
A=jsondecode(fileread(fullfile(out,'component_tests.json')));
[~,m]=fileparts(source);load_system(source);
closeSource=onCleanup(@() close_system(m,0)); %#ok<NASGU>
p=A.parameters;
h='p0_current_component';new_system(h);
closeHarness=onCleanup(@() close_system(h,0)); %#ok<NASGU>
% Include both signs, zero and near-boundary values, small current budgets,
% negative q requests, and d requests beyond either edge of the circle.
[id,iq,vq]=ndgrid([-2*p.Is_max -p.Is_max-1 -p.Is_max -1 0 1 p.Is_max p.Is_max+1 2*p.Is_max], ...
    [-2*p.Is_max -p.Is_max -10 -1 0 1 10 p.Is_max 2*p.Is_max], ...
    [0 .01 1 9 10 p.Is_max 2*p.Is_max]);
id=id(:)';iq=iq(:)';vq=vq(:)';
for n={'lim1','lim','Min2','Square','Square1','Sum1','Saturation','Sqrt'}
    add_block([m '/' n{1}],[h '/' n{1}]);
end
for e={'id','iq','vq','imax'}
    n=e{1};
    switch n,case 'id',v=id;case 'iq',v=iq;case 'vq',v=vq;case 'imax',v=p.Is_max;end
    if strcmp(n,'imax')
        add_block('simulink/Sources/Constant',[h '/' n],'Value',mat2str(v,17));
    else
        data=[(0:numel(v)-1)' v(:)];
        add_block('simulink/Sources/From Workspace',[h '/' n], ...
            'VariableName',mat2str(data,17),'SampleTime','1','Interpolate','off', ...
            'OutputAfterFinalValue','Holding final value');
    end
end
lines={'imax/1','lim1/1';'id/1','lim1/2';'imax/1','Square/1'; ...
    'lim1/1','Square1/1';'Square/1','Sum1/1';'Square1/1','Sum1/2'; ...
    'Sum1/1','Saturation/1';'Saturation/1','Sqrt/1';'Sqrt/1','Min2/1'; ...
    'vq/1','Min2/2';'Min2/1','lim/1';'iq/1','lim/2'};
for k=1:size(lines,1),add_line(h,lines{k,1},lines{k,2});end
for pair={'lim1','lim','Min2'}
    n=pair{1};add_block('simulink/Sinks/To Workspace',[h '/' n '_out'], ...
        'VariableName',n,'SaveFormat','Array');add_line(h,[n '/1'],[n '_out/1']);
end
set_param(h,'SolverType','Fixed-step','Solver','FixedStepDiscrete','FixedStep','1','StopTime',num2str(numel(id)-1));
save_system(h,fullfile(out,[h '.slx']));
r=sim(h,'ReturnWorkspaceOutputs','on');d=reshape(r.get('lim1'),1,[]);q=reshape(r.get('lim'),1,[]);
budget=reshape(r.get('Min2'),1,[]);expectedD=min(max(id,-p.Is_max),p.Is_max);
currentBudget=sqrt(max(0,p.Is_max^2-expectedD.^2));expectedBudget=min(currentBudget,vq);
assert(max(abs(d-expectedD))<1e-10 && max(abs(budget-expectedBudget))<1e-10);
assert(all(isfinite(d)) && all(isfinite(q)) && all(hypot(d,q)<=p.Is_max+1e-10));
assert(all(q.*iq>=0) && all(abs(q)<=abs(iq)+1e-10) && all(abs(q)<=budget+1e-10));
A.currentReferenceHarness=struct('cases',numel(id),'passed',true, ...
    'maxReferenceCurrent',max(hypot(d,q)),'maximumBoundExcess',max(hypot(d,q)-p.Is_max), ...
    'hardMinResidual',max(abs(budget-expectedBudget)), ...
    'scope','Copied actual lim1, lim, Min2, squares, subtraction, saturation and sqrt; wiring independently checked against saved configuration.');
A.sourceUnchanged=strcmp(A.sha256,fwl_sha256(source));assert(A.sourceUnchanged);
fid=fopen(fullfile(out,'component_tests.json'),'w');assert(fid>=0);
fprintf(fid,'%s\n',jsonencode(A,PrettyPrint=true));fclose(fid);
fprintf('P0 component tests: %d current-reference cases passed.\n',numel(id));
end
