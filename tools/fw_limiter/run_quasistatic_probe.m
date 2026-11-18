function run_quasistatic_probe(runRoot, sourceModel)
% Reproduce the saved Id=0 experiment; add observations only.
runRoot=char(java.io.File(runRoot).getCanonicalPath());
sourceModel=char(java.io.File(sourceModel).getCanonicalPath());
assert(~isfile(fullfile(runRoot,'aug_quasistatic_saved.mat')), ...
    'Use a new folder; existing results must not be overwritten.');
A=inspect_p0_model(sourceModel,fullfile(runRoot,'inspection'));
extra={
    'Subsystem4',1,'phase_voltage'
    'Subsystem4',2,'phase_current'
    'Product5',1,'phase_voltage_source'
    'Product3',1,'P_mech_sensor'
    'Idc_calc',2,'P_elec_calc'
    'PS-Simulink Converter1',1,'theta_mech'
    'VectorBase',7,'theta_work'
    'VectorBase/UqLimiter/Sum4',1,'q_budget_square_raw'
    };
run_aug('quasistatic_saved',A.stopTime,struct(),cell(0,3),1,runRoot,sourceModel,extra);
assert(strcmp(fwl_sha256(sourceModel),A.sha256));
fprintf('QUASISTATIC saved experiment completed; source unchanged.\n');
end
