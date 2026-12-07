function run_cause(variant,nominal,work)
% Reproduce the two compact profiles with one intervention in a scratch SLX.
% Example from the project root: addpath('docs/data/control_fixes/f07_latch_repro'); run_cause('unload')
if nargin<2, nominal=false; end
variant=validatestring(variant,{'bound','no_floor','share','release','unload','unload_zero'});
root=fileparts(fileparts(fileparts(fileparts(fileparts(mfilename('fullpath'))))));
if nargin<3, work=fullfile(root,'tmp','f07_latch_cause'); end
src=fullfile(root,'F07qs_latch_repro.slx');
originalPath=path;
restorePath=onCleanup(@()path(originalPath));
addpath(fullfile(root,'tools','fw_limiter'));
assert(strcmp(fwl_sha256(src),'b6026adac72c16f7af3f2d42fe91d484e0bd14b5a0fc2a68f38885c0fa87d48e'), ...
    'The reproduction model differs from the measured snapshot.');
m='F07qs_probe';
assert(~bdIsLoaded(m),'A diagnostic copy is already open.');
suffix='';
if nominal, suffix='_nominal'; end
folder=fullfile(work,[variant suffix]);
if isfolder(folder), folder=tempname(folder); end
mkdir(folder);
fprintf('Results: %s\n',folder);
original=pwd;
cd(folder); restore=onCleanup(@()cd(original));
oldCfg=Simulink.fileGenControl('getConfig');
restoreCfg=onCleanup(@()Simulink.fileGenControl('setConfig','config',oldCfg));
Simulink.fileGenControl('set','CacheFolder',folder,'CodeGenFolder',folder,'createDir',true);
copyfile(src,[m '.slx']);
load_system(m); cleanup=onCleanup(@()close_system(m,0));
ws=get_param(m,'ModelWorkspace');
unload=any(strcmp(variant,{'unload','unload_zero'}));
if unload || strcmp(variant,'bound')
    assert(strcmp(get_param([m '/Gain19'],'Gain'),'5'));
    set_param([m '/Gain19'],'Gain','1');
end
if any(strcmp(variant,{'no_floor','unload_zero'}))
    set_param([m '/Saturation6'],'LowerLimit','0');
end
if unload || any(strcmp(variant,{'share','release'}))
    v=[m '/VectorBase'];
    % Reserve at least the proportional part of the q correction, clipped to U.
    add_block('simulink/User-Defined Functions/MATLAB Function',[v '/d budget'], ...
        'Position',[200 15 300 70]);
    chart=sfroot().find('-isa','Stateflow.EMChart','Path',[v '/d budget']);
    chart.Script=sprintf(['function bd = d_budget(u, eq, kp)\n' ...
        'r = min(abs(kp*eq),u);\nbd=sqrt(max(0.0,(u-r)*(u+r)));\nend\n']);
    if unload
        chart.Script=sprintf(['function bd = d_budget(u, eq, kp, iq)\n' ...
            'r=0.0;\nif iq*eq<0.0\nr=min(abs(kp*eq),u);\nend\n' ...
            'bd=sqrt(max(0.0,(u-r)*(u+r)));\nend\n']);
    end
    add_block('simulink/Sources/Constant',[v '/Kpq probe'],'Value','piBandwidth*Lq', ...
        'Position',[50 70 100 95]);
    delete_line(v,'Gain/1','Sum9/2');
    delete_line(v,'Gain/1','Gain5/1');
    add_line(v,'Gain/1','d budget/1','autorouting','on');
    add_line(v,'Sum1/1','d budget/2','autorouting','on');
    add_line(v,'Kpq probe/1','d budget/3','autorouting','on');
    if unload
        add_line(v,'From23/1','d budget/4','autorouting','on');
    end
    budget='d budget/1';
    if strcmp(variant,'release')
        add_block('simulink/Sources/Step',[v '/Release test'], ...
            'Time','probeTriggerTime','Before','0','After','1','SampleTime','FocDiscrTime');
        add_block('simulink/Signal Routing/Switch',[v '/Budget selector'],'Threshold','0.5');
        add_line(v,budget,'Budget selector/1','autorouting','on');
        add_line(v,'Release test/1','Budget selector/2','autorouting','on');
        add_line(v,'Gain/1','Budget selector/3','autorouting','on');
        budget='Budget selector/1';
    end
    add_line(v,budget,'Sum9/2','autorouting','on');
    add_line(v,budget,'Gain5/1','autorouting','on');
end
for id='AB'
    tag=find_system(m,'SearchDepth',1,'FindAll','on','Type','annotation','Tag',['repro' id]);
    set_param(0,'CurrentSystem',m); eval(get_param(tag,'ClickFcn'));
    if nominal
        for key={'deltaPsi','deltaLd','deltaLq','deltaRs'}, ws.assignin(key{1},0); end
    end
    if strcmp(variant,'release')
        if id=='A', ws.assignin('probeTriggerTime',1.10); else, ws.assignin('probeTriggerTime',1.80); end
    end
    save_system(m);
    fprintf('START %s %s %d kp=%.3f\n',variant,id,nominal,ws.evalin('piBandwidth*Lq'));
    out=sim(m,'ReturnWorkspaceOutputs','on');
    assert(abs(out.tout(end)-str2double(get_param(m,'StopTime')))<1.1e-5);
    logs=out.logsout; vars=struct();
    for name={'id','iq','idref','iqref','ed','eq','wcmd','w','qext','qfiltered','ud','uq','bq','vdc','torque','abc','enorm','cmd'}
        key=name{1}; ts=logs.getElement(key).Values; x=squeeze(ts.Data); t=ts.Time(:);
        if size(x,1)~=numel(t), x=x.'; end
        assert(all(isfinite(x),'all'));
        vars.(key)=double(x); vars.([key '_t'])=t;
    end
    save([id '.mat'],'-struct','vars','-v7');
    fprintf('DONE %s %s %d\n',variant,id,nominal);
    clear out logs vars ts;
end
end
