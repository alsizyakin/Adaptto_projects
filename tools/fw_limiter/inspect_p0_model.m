function A = inspect_p0_model(sourceModel, outputDir)
% Export actual saved configuration, connections and compiled sample times.
% Source is loaded read-only; compilation products stay below outputDir.
source = char(java.io.File(sourceModel).getCanonicalPath());
out = char(java.io.File(outputDir).getCanonicalPath());
if ~isfolder(out), mkdir(out); end
cache = fullfile(out, 'cache'); if ~isfolder(cache), mkdir(cache); end
oldpwd = pwd; restore = onCleanup(@() cd(oldpwd)); %#ok<NASGU>
oldcfg = Simulink.fileGenControl('getConfig');
restoreCfg = onCleanup(@() Simulink.fileGenControl('setConfig','config',oldcfg)); %#ok<NASGU>
Simulink.fileGenControl('set','CacheFolder',cache,'CodeGenFolder',cache,'createDir',true);
cd(cache);
A = inspect_f06_model(source, out);
[~,m] = fileparts(source); load_system(source);
closeModel = onCleanup(@() close_system(m,0)); %#ok<NASGU>
ws = get_param(m,'ModelWorkspace'); vars = whos(ws);
for k=1:numel(vars)
    value = ws.getVariable(vars(k).name);
    if isnumeric(value) || islogical(value) || ischar(value) || isstruct(value)
        A.workspace.(vars(k).name) = value;
    end
end
for name={'Solver','SolverType','FixedStep','MaxStep','RelTol','AbsTol','SimulationMode','StartTime','StopTime'}
    A.simulation.(name{1}) = get_param(m,name{1});
end
blocks = find_system(m,'SearchDepth',2,'LookUnderMasks','none','FollowLinks','off','Type','Block');
A.blocks = cell(numel(blocks),1);
functionsDir=fullfile(out,'functions'); if ~isfolder(functionsDir),mkdir(functionsDir);end
for k=1:numel(blocks)
    b=blocks{k}; B=struct('path',extractAfter(b,[m '/']), ...
        'type',get_param(b,'BlockType'),'commented',get_param(b,'Commented'));
    if strcmp(B.type,'ManualSwitch'),B.currentSetting=get_param(b,'CurrentSetting');end
    dp=get_param(b,'DialogParameters');
    if ~isstruct(dp),dp=struct();end
    for key=fieldnames(dp)'
        try
            value=get_param(b,key{1}); B.dialog.(key{1})=value;
            if ischar(value)
                try
                    resolved=ws.evalin(value);
                    if isnumeric(resolved) || islogical(resolved),B.resolved.(key{1})=resolved;end
                catch
                end
            end
        catch
        end
    end
    pc=get_param(b,'PortConnectivity'); B.ports=cell(numel(pc),1);
    for j=1:numel(pc)
        C=struct('type',pc(j).Type,'sourcePort',pc(j).SrcPort+1,'destinationPort',pc(j).DstPort+1);
        C.source={};C.destination={};
        for h=pc(j).SrcBlock(:)'
            if h>0,C.source{end+1}=extractAfter(getfullname(h),[m '/']);end
        end
        for h=pc(j).DstBlock(:)'
            if h>0,C.destination{end+1}=extractAfter(getfullname(h),[m '/']);end
        end
        B.ports{j}=C;
    end
    try
        cfg=get_param(b,'MATLABFunctionConfiguration');
        B.functionConfiguration=struct('updateMethod',cfg.UpdateMethod, ...
            'sampleTime',cfg.SampleTime,'systemSampleTime',get_param(b,'SystemSampleTime'), ...
            'directFeedthrough',cfg.AllowDirectFeedthrough);
        name=matlab.lang.makeValidName(B.path);
        B.functionFile=['functions/' name '.m'];
        fid=fopen(fullfile(functionsDir,[name '.m']),'w');assert(fid>=0);
        fprintf(fid,'%s',cfg.FunctionScript);fclose(fid);
    catch
    end
    A.blocks{k}=B;
end
% Save the static evidence even if compilation fails.
writejson(fullfile(out,'configuration.json'),A);
feval(m,[],[],[],'compile');
terminate=onCleanup(@() feval(m,[],[],[],'term'));
for k=1:numel(blocks)
    try,A.blocks{k}.compiledSampleTime=get_param(blocks{k},'CompiledSampleTime');
    catch err,A.blocks{k}.compiledSampleTimeError=err.message;
    end
end
clear terminate;
A.sourceUnchanged=strcmp(A.sha256,fwl_sha256(source));assert(A.sourceUnchanged);
writejson(fullfile(out,'configuration.json'),A);
fprintf('P0: exported %d blocks, workspace, function code and compiled rates.\n',numel(blocks));
end

function writejson(path,value)
fid=fopen(path,'w');assert(fid>=0);c=onCleanup(@() fclose(fid)); %#ok<NASGU>
fprintf(fid,'%s\n',jsonencode(value,PrettyPrint=true));
end
