function run_saved_review(useEstimates)
% RUN_SAVED_REVIEW Reproduce the saved F06/F07 comparison on working copies.
%   run_saved_review(true)   uses the saved estimator switch settings (E/E).
%   run_saved_review(false)  selects constant parameters (C/C).
%   Each call writes config.json and raw_work.mat under tmp/qs_review_20261118.

if nargin == 0
    useEstimates = true;
end

scriptFolder = fileparts(mfilename('fullpath'));
root = fileparts(fileparts(fileparts(fileparts(scriptFolder))));
workFolder = fullfile(root, 'tmp', 'qs_review_20261118');
versions = {'F06', 'F07'};
expectedSHA256 = {
    '54ffc30c1d4eb3215b712dca701b16fb50a0eb5bf4ba967e8e0e31b2cfaf08d0'
    '4dd7b5fe416ae3b2e6676265e5e3beeb26b8bdc8241940920cce4a729d5c90bd'
};

sources = cell(size(versions));
for k = 1:numel(versions)
    filename = ['ideal_source_drive_Idff_aug_param_' versions{k} 'qs_test.slx'];
    sources{k} = fullfile(root, filename);
    verifyModelHash(sources{k}, expectedSHA256{k});
end

originalFolder = pwd;
restoreFolder = onCleanup(@() cd(originalFolder));
originalFolders = Simulink.fileGenControl('getConfig');
restoreFileGen = onCleanup(@() Simulink.fileGenControl( ...
    'setConfig', 'config', originalFolders));

for k = 1:numel(versions)
    version = versions{k};
    caseLabel = version;
    if ~useEstimates
        caseLabel = [version '_CC'];
    end
    runCase(version, sources{k}, expectedSHA256{k}, ...
        fullfile(workFolder, caseLabel), useEstimates);
end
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

function runCase(version, source, expected, caseFolder, useEstimates)
if ~isfolder(caseFolder)
    mkdir(caseFolder);
end
model = ['baseline_' version];
target = fullfile(caseFolder, [model '.slx']);
copyfile(source, target);
verifyModelHash(target, expected);
Simulink.fileGenControl('set', 'CacheFolder', caseFolder, ...
    'CodeGenFolder', caseFolder, 'createDir', true);
cd(caseFolder);
load_system(target);
closeModel = onCleanup(@() close_system(model, 0));

if ~useEstimates
    set_param([model '/Manual Switch'], 'CurrentSetting', '0');
    set_param([model '/Manual Switch2'], 'CurrentSetting', '0');
end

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

% Replace broad model logging with the nine signals used for this comparison.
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
