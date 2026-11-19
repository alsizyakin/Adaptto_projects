function run_pair(position)
% From the project root run run_pair(0) and run_pair(1) in distinct MATLAB processes.
validateattributes(position,{'numeric'},{'scalar','integer','>=',0,'<=',1});
% Run the saved F06 feedback experiment; all project-root model contents are copied.
root=pwd;
folder=fullfile(root,'tmp','qs_switch4_20261119');
restoreFolder=onCleanup(@() cd(root));
caseFolder=fullfile(folder, sprintf('sw%d',position));
if ~isfolder(caseFolder), mkdir(caseFolder); end
source=fullfile(root, 'ideal_source_drive_Idff_aug_param_F06qs_test.slx');
expected='a846789331b8185d6c40ba0553708f657922099af3d87cd32b56ef9465b9d1f8';
savedSource=fullfile(folder, 'source_f06.slx');
if ~isfile(savedSource)
    verifyModelHash(source, expected);
    copyfile(source, savedSource);
end
verifyModelHash(savedSource, expected);
version='F06';
model = sprintf('pair_%s_sw%d',version,position);
target = fullfile(caseFolder, [model '.slx']);
copyfile(savedSource, target);
verifyModelHash(target, expected);
Simulink.fileGenControl('set', 'CacheFolder', caseFolder, ...
    'CodeGenFolder', caseFolder, 'createDir', true);
cd(caseFolder);
load_system(target);
closeModel = onCleanup(@() close_system(model, 0));

swPath=[model '/Manual Switch4'];
savedPosition=get_param(swPath,'CurrentSetting');
set_param(swPath,'CurrentSetting',num2str(position));
workspace = get_param(model, 'ModelWorkspace');
parameters = {'Rs', 'Ld', 'Lq', 'Psi', 'deltaRs', 'deltaPsi', ...
    'deltaLd', 'deltaLq', 'Is_max', 'VDC', 'PolePairs', ...
    'FocDiscrTime', 'mFW', 'mMaxCurrent'};
cfg = struct;
for k = 1:numel(parameters)
    name = parameters{k};
    cfg.(name) = workspace.getVariable(name);
end
cfg.savedSwitch4=savedPosition;
switchSuffix = {'', '1', '2', '3','4'};
for k = 1:numel(switchSuffix)
    switchPath = [model '/Manual Switch' switchSuffix{k}];
    cfg.(['switch' num2str(k - 1)]) = get_param(switchPath, 'CurrentSetting');
end
cfg.stop = get_param(model, 'StopTime');
cfg.mode = get_param(model, 'SimulationMode');
cfg.sourceSHA256 = expected;
cfg.Kpsi = wsvalue(model,'Constant17',workspace);
cfg.qbias = wsvalue(model,'Constant18',workspace);
cfg.gain19 = workspace.evalin(get_param([model '/Gain19'],'Gain'));
configText = jsonencode(cfg);
fprintf('%s CONFIG %s\n', version, configText);
writeConfig(fullfile(caseFolder, 'config.json'), configText);

% Capture references, PI internal signals, FW signals, drive and machine outputs.
lines = find_system(model, 'FindAll', 'on', 'Type', 'line');
for k = 1:numel(lines)
    try
        set_param(lines(k), 'DataLogging', 'off');
    catch
        % Simulink exposes logging only on supported signal lines.
    end
end
scopes = find_system(model, 'LookUnderMasks', 'all', 'BlockType', 'Scope');
for k = 1:numel(scopes)
    try
        set_param(scopes{k}, 'DataLogging', 'off');
    catch
        % Some scope variants do not expose this parameter.
    end
end
set_param(model, 'SaveOutput', 'off', 'SaveState', 'off', ...
    'SaveFinalState', 'off', 'SaveTime', 'on', 'TimeSaveName', 'tout', ...
    'SignalLogging', 'on', 'SignalLoggingName', 'logsout');
try
    set_param(model, 'SimscapeLogType', 'none');
catch
    % Simscape logging is optional for this comparison.
end

vectorBase = [model '/VectorBase'];
add_block('simulink/Signal Routing/Mux', [vectorBase '/review_ref'], 'Inputs', '2');
add_block('simulink/Sinks/Terminator', [vectorBase '/review_end']);
add_line(vectorBase, 'Idreq/1', 'review_ref/1');
add_line(vectorBase, 'Iqreq/1', 'review_ref/2');
add_line(vectorBase, 'review_ref/1', 'review_end/1');

% Rows specify block path, output port number, and recorded signal name.
signals = {
    'VectorBase/review_ref', 1, 'ref'
    'Bus Selector', 1, 'id'
    'Bus Selector', 2, 'iq'
    'Subsystem4', 2, 'abc'
    'VectorBase', 3, 'ud'
    'VectorBase', 4, 'uq'
    'fw_trim', 4, 'enorm'
    'fw_trim', 3, 'cmd'
    'fw_trim', 2, 'x'
    'PS-Simulink Converter2', 1, 'speed'
    'PS-Simulink Converter3', 1, 'torque'
    'Sum11', 1, 'radial'
    'Gain19', 1, 'negq'
    'Gain20', 1, 'negq_new'
    'Manual Switch4', 1, 'switch4'
    'Max3', 1, 'max3'
    'VectorBase', 9, 'branch_bound'
    'Max2', 1, 'eu_raw'
    'Low-Pass Filter (Discrete or Continuous)1', 1, 'eu'
    'Max1', 1, 'psimin'
    'Product1', 1, 'ff'
    'Min2', 1, 'iqlim'
    'Divide4', 1, 'iqvl'
    'Sqrt', 1, 'iqcl'
    'Manual Switch3', 1, 'extq'
    'Manual Switch', 1, 'psi'
    'Manual Switch2', 1, 'lq'
    'Gain8', 1, 'ufw'
    'VectorBase/UqLimiter', 1, 'uqlim'
    'VectorBase/PID Controller3/Sum/Sum_PI/Sum', 1, 'rawd'
    'VectorBase/PID Controller4/Sum/Sum_PI/Sum', 1, 'rawq'
    'VectorBase/PID Controller3', 1, 'pidlimd'
    'VectorBase/PID Controller4', 1, 'pidlimq'
    'VectorBase/PID Controller3/Integrator/Discrete/Integrator', 1, 'intd'
    'VectorBase/PID Controller4/Integrator/Discrete/Integrator', 1, 'intq'
    'VectorBase/Product', 1, 'dcomp'
    'VectorBase/Sum11', 1, 'qcomp'
};
for k = 1:size(signals, 1)
    ports = get_param([model '/' signals{k, 1}], 'PortHandles');
    set_param(ports.Outport(signals{k, 2}), 'DataLogging', 'on', ...
        'DataLoggingNameMode', 'Custom', 'DataLoggingName', signals{k, 3}, ...
        'DataLoggingDecimateData', 'off', 'DataLoggingLimitDataPoints', 'off');
end

save_system(model, target);
out = sim(model, 'ReturnWorkspaceOutputs', 'on');
assert(abs(out.tout(end) - str2double(cfg.stop)) < 1e-8);
data = struct;
for k = 1:size(signals, 1)
    name = signals{k, 3};
    if ~any(strcmp(name,out.logsout.getElementNames))
        fprintf('MISSING %s\n',name);
        continue
    end
    element = out.logsout.getElement(name);
    series = element.Values;
    data.(name) = struct('t', series.Time, 'y', squeeze(series.Data));
end
fprintf('EXTRACTED %d signals\n',length(fieldnames(data)));
clear out
save(fullfile(caseFolder, 'raw_pending.mat'), 'data', '-v7');
movefile(fullfile(caseFolder,'raw_pending.mat'),fullfile(caseFolder,'raw_work.mat'),'f');
fprintf('DONE %s sw%d\n', version,position);
end

function writeConfig(path, configText)
[file, message] = fopen(path, 'w');
assert(file >= 0, 'Review:WriteConfig', 'Cannot write %s: %s', path, message);
closeFile = onCleanup(@() fclose(file));
fwrite(file, configText);
end
function verifyModelHash(path, expected)
[file, message] = fopen(path, 'rb');
assert(file >= 0, 'Review:ReadModel', 'Cannot read %s: %s', path, message);
closeFile = onCleanup(@() fclose(file));
digest = java.security.MessageDigest.getInstance('SHA-256');
digest.update(fread(file, Inf, '*uint8'));
bytes = typecast(digest.digest(), 'uint8');
actual = lower(reshape(dec2hex(bytes, 2).', 1, []));
assert(strcmp(actual, expected), 'Review:SourceRevision', ...
    'Model SHA-256 mismatch for %s. Expected %s, found %s.', ...
    path, expected, actual);
end


function value=wsvalue(model,block,ws)
value=ws.evalin(get_param([model '/' block],'Value'));
end
