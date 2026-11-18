function A = run_release450_case(runRoot, sourceModel, spec)
% Scenario-only preparation of a frozen user F06; controller logic untouched.
d = fwl_dirs(fullfile(runRoot, spec.id));
frozen = fullfile(d.runs, 'baseline_source.slx');
assert(~isfile(frozen), 'release450:exists', 'Use a fresh case folder.');
copyfile(sourceModel, frozen);
load_system(frozen); m = 'baseline_source';
cleanup = onCleanup(@() close_system(m, 0));
ws = get_param(m, 'ModelWorkspace');
parameters = {'deltaLd','deltaLq','deltaPsi','deltaRs','VDC','Is_max'};
overrides = struct();
for k = 1:numel(parameters)
    name = parameters{k}; value = spec.(name);
    ws.assignin(name, value); overrides.(name) = value;
end
pc = get_param([m '/Simulink-PS Converter1'], 'PortConnectivity');
speedBlock = getfullname(pc(1).SrcBlock);
assert(strcmp(get_param(speedBlock, 'BlockType'), 'Lookup_n-D'));
if ~strcmp(spec.profile, 'saved')
    assert(max(abs(spec.speedValues)) <= 450 && all(diff(spec.speedTime) > 0));
    set_param(speedBlock, 'BreakpointsForDimension1', mat2str(spec.speedTime(:)', 16), ...
        'Table', mat2str(spec.speedValues(:)', 16));
    assert(all(diff(spec.iqTime) > 0));
    set_param([m '/Repeating Sequence'], 'rep_seq_t', mat2str(spec.iqTime(:)', 16), ...
        'rep_seq_y', ['Is_max*' mat2str(spec.iqFraction(:)', 16)]);
end
set_param(m, 'StopTime', num2str(spec.stopTime, 16));
% Optional user-authorized diagnostic mode; keep nominal controller constants
% in C even when the scenario changes the physical machine parameters.
if isfield(spec,'parameterMode')
    sources=parameter_sources(spec.parameterMode);
    selectorNames={'Manual Switch','Manual Switch2'};parameterNames={'Psi','Lq'};
    for k=1:2
        setting=num2str(sources.(parameterNames{k}));
        set_param([m '/' selectorNames{k}],'CurrentSetting',setting);
    end
end
selection = struct();
for pair = {'Manual Switch', 'Manual Switch2'}
    name = pair{1}; key = matlab.lang.makeValidName(name);
    block = [m '/' name]; ports = get_param(block, 'PortConnectivity');
    selection.(key).setting = get_param(block, 'CurrentSetting');
    selection.(key).inputs = {get_param(ports(1).SrcBlock, 'Name'), get_param(ports(2).SrcBlock, 'Name')};
end
save_system(m, frozen); clear cleanup;
structure=inspect_f06_model(frozen, d.runs);
expectedFF=true;
if isfield(spec,'expectedFFConnectionsConsistent'),expectedFF=spec.expectedFFConnectionsConsistent;end
assert(structure.ffConnectionsConsistent==expectedFF,'release450:ffConnection', ...
    'FF connections differ from the case contract. Standard comparisons require the same source at fw_trim input 1 and Sum6 input 2.');
writejson(fullfile(d.runs, 'scenario.json'), spec);
writejson(fullfile(d.runs, 'parameter_selection.json'), selection);
run_aug(spec.id, spec.stopTime, overrides, cell(0,3), 1, d.runs, frozen);
A = verify_f06_case(d.runs, spec.id, spec.profile, spec.deltaLd, sourceModel, overrides);
assert(abs(A.controlStructure.actualSampleTime-A.parameters.FocDiscrTime)<1e-12);
assert(A.speedProfile.maxMeasuredSpeed <= 450+1e-4, 'release450:speed', 'Speed exceeds test range.');
A.releaseScenario = spec; A.parameterSelection = selection;
if isfield(spec,'parameterMode')
    % Validate selector effects from the actual parameter signals, not just
    % the saved switch settings. These are diagnostic copies only.
    R=load(fullfile(d.runs,['aug_' spec.id '.mat']),'Psi_used','Lq_used','Psi_est','Lq_est');
    A.parameterMode=spec.parameterMode; A.parameterModeResidual=struct();
    A.parameterSources=sources;
    for key={'Psi','Lq'}
        name=key{1};used=R.([name '_used']);
        if ~sources.(name)
            residual=max(abs(used.y-A.parameters.(name)));
        else
            estimate=R.([name '_est']);
            assert(isequal(used.t,estimate.t),'release450:parameterGrid','Parameter observation grid differs.');
            residual=max(abs(used.y-estimate.y));
        end
        assert(residual<1e-12,'release450:parameterSelection','Selected parameter differs from mode contract.');
        A.parameterModeResidual.(name)=residual;
    end
end
summary = struct('sourceSha256', A.sourceSha256); summary.(spec.id) = A;
writejson(fullfile(d.runs, 'summary.json'), summary);
fprintf('RELEASE450 %s: Imax=%.6f A, q prolonged=%d, complete=1\n', ...
    spec.id, A.maxMeasuredCurrent, A.tracking_q.prolongedCount);
end

function sources=parameter_sources(mode)
switch mode
    case 'E', flags=[true true];
    case 'C', flags=[false false];
    case 'PsiE_LqC', flags=[true false];
    case 'PsiC_LqE', flags=[false true];
    otherwise, error('release450:parameterMode','Unknown parameter mode: %s',mode);
end
sources=struct('Psi',flags(1),'Lq',flags(2));
end

function writejson(path, value)
fid=fopen(path,'w'); assert(fid>=0); c=onCleanup(@() fclose(fid)); %#ok<NASGU>
fprintf(fid,'%s\n',jsonencode(value,PrettyPrint=true));
end
