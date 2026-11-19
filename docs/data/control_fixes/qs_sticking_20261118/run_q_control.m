function run_q_control(control)
% From the project root, call with 'hold' or 'slow_q' on the saved source.
control = validatestring(control, {'hold','slow_q'});
root = pwd;
expected = '09dc13c32b631273a6a5637a1b9e6f35255cae71d3aa6cada9d5ad089c631a5f';
source = fullfile(root, 'ideal_source_drive_Idff_aug_param_F06qs_test.slx');
verifyModelHash(source, expected);
restore = onCleanup(@() cd(root));
runCase('F06', source, expected, fullfile(root, 'tmp', 'qs_sticking_20261118', control), control);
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

function runCase(version, source, expected, caseFolder, control)
if ~isfolder(caseFolder)
    mkdir(caseFolder);
end
model = [control '_' version];
target = fullfile(caseFolder, [model '.slx']);
copyfile(source, target);
verifyModelHash(target, expected);
Simulink.fileGenControl('set', 'CacheFolder', caseFolder, ...
    'CodeGenFolder', caseFolder, 'createDir', true);
cd(caseFolder);
load_system(target);
closeModel = onCleanup(@() close_system(model, 0));

% Gate only the selected scenario input. Retain the original source through 2 s.
scenario = [model '/Manual Switch3'];
connections = get_param(scenario, 'PortConnectivity');
source = getfullname(connections(2).SrcBlock);
[~,sourceName] = fileparts(source);
delete_line(model, [sourceName '/1'], 'Manual Switch3/2');
add_block('simulink/Sources/Step',[model '/hold_after_2'], ...
    'Time','2','Before','0','After','1');
if strcmp(control,'hold')
    add_block('simulink/Sources/Constant',[model '/control_profile'], 'Value','Is_max');
else
    add_block(source, [model '/control_profile']);
    set_param([model '/control_profile'], ...
        'rep_seq_t','[0 .3 .4 .8 .9 1]', 'rep_seq_y','Is_max*[.5 -1 -1 1 1 .5]');
end
add_block('simulink/Signal Routing/Switch',[model '/scenario_q'], ...
    'Criteria','u2 >= Threshold','Threshold','0.5');
add_line(model,'control_profile/1','scenario_q/1');
add_line(model,'hold_after_2/1','scenario_q/2');
add_line(model,[sourceName '/1'],'scenario_q/3');
add_line(model,'scenario_q/1','Manual Switch3/2');

workspace = get_param(model, 'ModelWorkspace');
parameters = {'Rs', 'Ld', 'Lq', 'Psi', 'deltaRs', 'deltaPsi', ...
    'deltaLd', 'deltaLq', 'Is_max', 'VDC', 'PolePairs', ...
    'FocDiscrTime', 'mFW', 'mMaxCurrent'};
cfg = struct;
for k = 1:numel(parameters)
    name = parameters{k};
    cfg.(name) = workspace.getVariable(name);
end
switchSuffix = {'', '1', '2', '3'};
for k = 1:numel(switchSuffix)
    switchPath = [model '/Manual Switch' switchSuffix{k}];
    cfg.(['switch' num2str(k - 1)]) = get_param(switchPath, 'CurrentSetting');
end
cfg.stop = get_param(model, 'StopTime');
cfg.mode = get_param(model, 'SimulationMode');
configText = jsonencode(cfg);
fprintf('%s CONFIG %s\n', version, configText);
writeConfig(fullfile(caseFolder, 'config.json'), configText);

% Record controller and plant signals needed to compare the two scenarios.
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
    'VectorBase/review_ref',  1, 'ref'
    'Bus Selector',          1, 'id'
    'Bus Selector',          2, 'iq'
    'Subsystem4',            2, 'abc'
    'VectorBase',            3, 'ud'
    'VectorBase',            4, 'uq'
    'scenario_q',            1, 'external_q'
    'PS-Simulink Converter3',1, 'torque'
    'fw_trim',               4, 'enorm'
    'fw_trim',               3, 'cmd'
    'PS-Simulink Converter2', 1, 'speed'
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
    element = out.logsout.getElement(name);
    series = element.Values;
    data.(name) = struct('t', series.Time, 'y', squeeze(series.Data));
end
save(fullfile(caseFolder, 'raw_work.mat'), 'data', '-v7');
fprintf('DONE %s\n', version);
end

function writeConfig(path, configText)
[file, message] = fopen(path, 'w');
assert(file >= 0, 'Review:WriteConfig', 'Cannot write %s: %s', path, message);
closeFile = onCleanup(@() fclose(file));
fwrite(file, configText);
end
