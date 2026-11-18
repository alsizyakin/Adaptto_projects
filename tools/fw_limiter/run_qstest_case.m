function A = run_qstest_case(runRoot, sourceModel, spec)
% Run one authorized factor case on a copy. No raw SimulationOutput is saved.
% spec: id, deltaLd/Lq/Psi/Rs, parameterMode, ffGain, [ffEnabled].
% Optional metricWindows: struct array with name, from_s, to_s.
% Optional sampleTimes: requested times; snapshots use nearest native samples.
% All extrema, durations and window statistics use native logged samples.
% curves.mat (-v7) contains t and traces.<name>.y/min/max/mean/rms, 0.25 ms bins.
runRoot=char(java.io.File(runRoot).getCanonicalPath());
sourceModel=char(java.io.File(sourceModel).getCanonicalPath());
assert(isvarname(spec.id),'qstest:id','Use a MATLAB identifier as case id.');
outdir=fullfile(runRoot,spec.id); if ~isfolder(outdir),mkdir(outdir);end
assert(~isfile(fullfile(outdir,'curves.mat')) && ~isfile(fullfile(outdir,'summary.json')), ...
    'qstest:exists','Completed results must not be overwritten.');
sourceHash=fwl_sha256(sourceModel);
if isfield(spec,'sourceSha256'),assert(strcmp(sourceHash,spec.sourceSha256));end
for key={'deltaLd','deltaLq','deltaPsi','deltaRs'}
    assert(isfield(spec,key{1}) && abs(spec.(key{1}))<=0.2+eps);
end
assert(isfinite(spec.ffGain) && spec.ffGain>=0);
flags=modeFlags(spec.parameterMode);
if ~isfield(spec,'ffEnabled'),spec.ffEnabled=spec.ffGain~=0;end
spec.sourceSha256=sourceHash;
jsonfile(fullfile(outdir,'scenario.json'),spec);
cache=fullfile(outdir,'cache'); if ~isfolder(cache),mkdir(cache);end
oldcfg=Simulink.fileGenControl('getConfig');
restoreCfg=onCleanup(@() Simulink.fileGenControl('setConfig','config',oldcfg)); %#ok<NASGU>
Simulink.fileGenControl('set','CacheFolder',cache,'CodeGenFolder',cache,'createDir',true);
oldpwd=pwd; cd(cache); restorePwd=onCleanup(@() cd(oldpwd)); %#ok<NASGU>
m=['qst_' spec.id]; dst=fullfile(outdir,[m '.slx']);copyfile(sourceModel,dst);
load_system(dst); closeModel=onCleanup(@() close_system(m,0)); %#ok<NASGU>
ws=get_param(m,'ModelWorkspace');
before=configuration(m);
for key={'deltaLd','deltaLq','deltaPsi','deltaRs'}
    ws.assignin(key{1},spec.(key{1}));
end
set_param([m '/Manual Switch'],'CurrentSetting',num2str(flags(1)));
set_param([m '/Manual Switch2'],'CurrentSetting',num2str(flags(2)));
set_param([m '/Constant24'],'Value',num2str(spec.ffGain,17));
set_param([m '/Manual Switch1'],'CurrentSetting',num2str(~spec.ffEnabled));
after=configuration(m);
% Only the four physical-machine errors and the three switches/FF gain vary.
check=after; reference=before;
for key={'deltaLd','deltaLq','deltaPsi','deltaRs'}
    check.workspace=rmfield(check.workspace,key{1});
    reference.workspace=rmfield(reference.workspace,key{1});
end
check=rmfield(check,{'selection','ffGain'});
reference=rmfield(reference,{'selection','ffGain'});
assert(isequaln(check,reference),'qstest:invariant','Unapproved configuration change.');
jsonfile(fullfile(outdir,'configuration.json'),after);
windows=metricWindows(spec,str2double(after.solver.StopTime));
if isfield(spec,'sampleTimes')
    st=spec.sampleTimes;
    assert(isnumeric(st) && (isempty(st)||isvector(st)) && ...
        all(isfinite(st(:))) && all(st(:)>=0) && ...
        all(st(:)<=str2double(after.solver.StopTime)), ...
        'qstest:sampleTimes','sampleTimes must be finite times inside 0..StopTime.');
end

% Disable pre-existing recording, not controller execution.
lines=find_system(m,'FindAll','on','Type','line');
for h=lines(:)'
    try,set_param(h,'DataLogging','off');catch,end
end
set_param(m,'SaveOutput','off','SaveState','off','SaveFinalState','off', ...
    'SaveTime','on','TimeSaveName','tout','SignalLogging','on','SignalLoggingName','logsout');
try,set_param(m,'SimscapeLogType','none');catch,end
scopes=find_system(m,'LookUnderMasks','all','FollowLinks','off','BlockType','Scope');
for k=1:numel(scopes)
    try,set_param(scopes{k},'DataLogging','off');catch,end
end
fw=[m '/fw_trim'];
fwcfg=get_param(fw,'MATLABFunctionConfiguration');
assert(contains(fwcfg.FunctionScript,'fw_trim_persistent'));
assert(abs(ws.evalin(fwcfg.SampleTime)-after.workspace.FocDiscrTime)<1e-15);
% Dedicated observation branches avoid virtual selected-parameter signals.
observeTag(m,'Psi_est','Psi_used');
observeTag(m,'Lq_est','Lq_used');
add_block('simulink/Signal Routing/Mux',[m '/VectorBase/qstest_Iref'],'Inputs','2');
add_block('simulink/Sinks/Terminator',[m '/VectorBase/qstest_Iref_sink']);
add_line([m '/VectorBase'],'Idreq/1','qstest_Iref/1');
add_line([m '/VectorBase'],'Iqreq/1','qstest_Iref/2');
add_line([m '/VectorBase'],'qstest_Iref/1','qstest_Iref_sink/1');
% Check scaled FF truly reaches both the internal state projection and sum.
fpc=get_param(fw,'PortConnectivity');spc=get_param([m '/Sum6'],'PortConnectivity');
assert(fpc(1).SrcBlock==spc(2).SrcBlock && fpc(1).SrcPort==spc(2).SrcPort, ...
    'qstest:ff','FF paths are inconsistent.');
% Archive label Ulim is the separate d-axis limit (VectorBase/Gain),
% not the total voltage-circle radius. qstest_analysis audits/reconstructs Umax.
% Iq_voltLim is before Gain15; its exact gain is saved in configuration.json.
sig={
 'Bus Selector',1,'Id'; 'Bus Selector',2,'Iq';
 'lim1',1,'Idreq'; 'lim',1,'Iqreq'; 'Constant22',1,'Iq_request';
 'Min2',1,'IqLim'; 'Sqrt',1,'Iq_curLim'; 'Divide4',1,'Iq_voltLim';
 'VectorBase/qstest_Iref',1,'Iref_dq';
 'VectorBase',3,'Ud'; 'VectorBase',4,'Uq';
 'Gain8',1,'Ufw'; 'VectorBase/Gain',1,'Ulim';
 'VectorBase/UqLimiter',1,'Uq_limit';
 'VectorBase/PID Controller3/Sum/Sum_PI/Sum',1,'PI_d_raw';
 'VectorBase/PID Controller4/Sum/Sum_PI/Sum',1,'PI_q_raw';
 'VectorBase/PID Controller3',1,'PI_d_limited';
 'VectorBase/PID Controller4',1,'PI_q_limited';
 'VectorBase/PID Controller3/Integrator/Discrete/Integrator',1,'integrator_d';
 'VectorBase/PID Controller4/Integrator/Discrete/Integrator',1,'integrator_q';
 'VectorBase/Product',1,'Ud_decoupling';
 'VectorBase/Sum11',1,'Uq_decoupling';
 'Min1',1,'FF_raw'; 'Product1',1,'FF_applied';
 'fw_trim',1,'trim'; 'fw_trim',2,'trim_state';
 'fw_trim',3,'psi_cmd'; 'fw_trim',4,'e_norm';
 'Sum6',1,'psi_sum'; 'Max1',1,'psi_min';
 'Low-Pass Filter (Discrete or Continuous)7',1,'Psi_est';
 'Low-Pass Filter (Discrete or Continuous)9',1,'Lq_est';
 'qstest_Psi_used',1,'Psi_used'; 'qstest_Lq_used',1,'Lq_used';
 'PS-Simulink Converter2',1,'speed';
 'PS-Simulink Converter3',1,'torque';
 'PS-Simulink Converter1',1,'theta_mech';
 'Subsystem4',1,'phase_voltage'; 'Subsystem4',2,'phase_current';
 'Product3',1,'P_mech_sensor'; 'Idc_calc',2,'P_elec';
 'SVPWM1',1,'duty_a'; 'SVPWM1',2,'duty_b'; 'SVPWM1',3,'duty_c';
 'SVPWM1',5,'overmod'; 'SVPWM1',6,'duty_violation';
 'sat_signed5',1,'w_el_sat'};
for k=1:size(sig,1)
    block=[m '/' sig{k,1}];
    assert(getSimulinkBlockHandle(block)>0,'qstest:signal','Missing signal block %s',block);
    ports=get_param(block,'PortHandles');
    set_param(ports.Outport(sig{k,2}),'DataLogging','on','DataLoggingNameMode','Custom', ...
        'DataLoggingName',sig{k,3},'DataLoggingDecimateData','off', ...
        'DataLoggingLimitDataPoints','off');
end
save_system(m,dst);
started=tic;
try
    % Caller may additionally apply an OS wall-time watchdog. Source solver
    % and simulation mode are retained; no timeout is faked as a completed run.
    simout=sim(m,'ReturnWorkspaceOutputs','on');
    elapsed=toc(started);
    fprintf('SIM_COMPLETE %s %.1fs\n',spec.id,elapsed);
    R=struct();
    for k=1:size(sig,1)
        name=sig{k,3};el=simout.logsout.getElement(name);
        R.(name)=series(el.Values.Time,el.Values.Data);
    end
    finalTime=simout.tout(end);
    clear simout
    fprintf('EXTRACTED %s %.1fs\n',spec.id,toc(started));
    stopTime=str2double(after.solver.StopTime);
    assert(abs(finalTime-stopTime)<1e-9*max(1,stopTime),'qstest:incomplete','Incomplete run.');
    P=after.workspace;
    R.Ud_raw=series(R.PI_d_raw.t,R.PI_d_raw.y-align(R.Ud_decoupling,R.PI_d_raw.t));
    R.Uq_raw=series(R.PI_q_raw.t,R.PI_q_raw.y+align(R.Uq_decoupling,R.PI_q_raw.t));
    for axis={'d','q'}
        key=axis{1};raw=R.(['PI_' key '_raw']);
        gap=raw.y-align(R.(['PI_' key '_limited']),raw.t);
        R.(['PI_' key '_clipping'])=series(raw.t,gap);
        R.(['PI_' key '_saturated'])=series(raw.t,double(abs(gap)>1e-3));
    end
    tcontrol=R.Id.t; refs=align(R.Iref_dq,tcontrol);
    R.Idref=series(tcontrol,refs(:,1)); R.Iqref=series(tcontrol,refs(:,2));
    R.error_d=series(tcontrol,R.Id.y-refs(:,1));
    R.error_q=series(tcontrol,align(R.Iq,tcontrol)-refs(:,2));
    R.Iabs_sampled=series(tcontrol,hypot(R.Id.y,align(R.Iq,tcontrol)));
    R.Iref_abs=series(tcontrol,hypot(refs(:,1),refs(:,2)));
    tn=R.phase_current.t;iabc=R.phase_current.y;
    assert(size(iabc,2)==3,'qstest:phases','Expected three phase currents.');
    theta=P.PolePairs*align(R.theta_mech,tn,'linear');
    alpha=(2*iabc(:,1)-iabc(:,2)-iabc(:,3))/3;beta=(iabc(:,2)-iabc(:,3))/sqrt(3);
    id=alpha.*cos(theta)+beta.*sin(theta);iq=-alpha.*sin(theta)+beta.*cos(theta);
    R.Id_physical=series(tn,id);R.Iq_physical=series(tn,iq);
    R.Iabs_physical=series(tn,sqrt(2/3*sum(iabc.^2,2)));
    realPsi=P.Psi*(1+P.deltaPsi);realLd=P.Ld*(1+P.deltaLd);realLq=P.Lq*(1+P.deltaLq);
    R.torque_from_phase=series(tn,1.5*P.PolePairs*(realPsi+(realLd-realLq)*id).*iq);
    ir=align(R.Iref_dq,tn);
    R.torque_ref_actual_machine=series(tn,1.5*P.PolePairs*(realPsi+(realLd-realLq)*ir(:,1)).*ir(:,2));
    R.torque_error=series(tn,align(R.torque,tn,'linear')-R.torque_ref_actual_machine.y);
    R.error_d_physical=series(tn,id-ir(:,1));R.error_q_physical=series(tn,iq-ir(:,2));
    R.P_mech=series(R.torque.t,R.torque.y.*align(R.speed,R.torque.t,'linear'));
    R.Uabs=series(R.Ud.t,hypot(R.Ud.y,align(R.Uq,R.Ud.t)));
    R.Uabs_raw=series(R.Ud_raw.t,hypot(R.Ud_raw.y,align(R.Uq_raw,R.Ud_raw.t)));
    A=struct('id',spec.id,'status','completed','completed',true,'finite',true, ...
        'sourceSha256',sourceHash,'modelSha256',fwl_sha256(dst),'spec',spec, ...
        'parameters',P,'elapsed_s',elapsed,'finalTime',finalTime,'stopTime',stopTime, ...
        'nativeSignalCount',numel(fieldnames(R)),'loggingDecimation',1,'plotBin_s',0.00025);
    A.invariants=struct('nonFactorConfigurationUnchanged',true,'ffPathsConsistent',true, ...
        'sourceUnchanged',strcmp(sourceHash,fwl_sha256(sourceModel)));
    assert(A.invariants.sourceUnchanged);
    A.nativePeakCurrent=max(R.Iabs_physical.y);
    A.sampledPeakCurrent=max(R.Iabs_sampled.y);
    A.maxReferenceCurrent=max(R.Iref_abs.y);
    A.nativeTorqueReconstructionResidual=max(abs(R.torque_from_phase.y-align(R.torque,tn,'linear')));
    A.physicalZeroSequenceResidual=max(abs(sum(iabc,2)));
    A.IdReferenceResidual=max(abs(refs(:,1)-align(R.Idreq,tcontrol)));
    A.IqReferenceResidual=max(abs(refs(:,2)-align(R.Iqreq,tcontrol)));
    A.ffGainResidual=max(abs(R.FF_applied.y-spec.ffEnabled*spec.ffGain*align(R.FF_raw,R.FF_applied.t)));
    assert(A.ffGainResidual<1e-10 && A.IdReferenceResidual<1e-9 && A.IqReferenceResidual<1e-9);
    for k=1:2
        names={'Psi','Lq'};name=names{k};s=R.([name '_used']);
        if flags(k),expected=align(R.([name '_est']),s.t);else,expected=P.(name);end
        res=max(abs(s.y-expected));A.parameterSelectionResidual.(name)=res;
        assert(res<1e-10,'qstest:selection','Selected parameter differs from requested mode.');
    end
    statsNames={'speed','Id','Iq','Idref','Iqref','Iabs_sampled','Iabs_physical', ...
        'error_d','error_q','error_d_physical','error_q_physical','torque','torque_error', ...
        'torque_ref_actual_machine','P_mech','P_elec','Ud','Uq','Uq_limit','Uabs','Uabs_raw', ...
        'FF_raw','FF_applied','trim','trim_state','psi_cmd','psi_sum','psi_min', ...
        'Psi_used','Lq_used','IqLim','e_norm','Iref_abs', ...
        'PI_d_raw','PI_q_raw','PI_d_limited','PI_q_limited', ...
        'integrator_d','integrator_q','Ud_decoupling','Uq_decoupling', ...
        'PI_d_clipping','PI_q_clipping','PI_d_saturated','PI_q_saturated'};
    for k=1:size(windows,1)
        name=windows{k,1};lo=windows{k,2};hi=min(windows{k,3},stopTime);
        W=struct('from_s',lo,'to_s',hi);
        for j=1:numel(statsNames)
            key=statsNames{j};W.(key)=windowStats(R.(key),lo,hi);
        end
        W.atPeakCurrent=atPeakCurrent(R,lo,hi);
        for axis={'d','q'}
            key=axis{1};
            W.antiwindup.(key)=antiwindupStats(R,key,lo,hi,after.currentPI.(key));
        end
        A.windows.(name)=W;
        fprintf('WINDOW %s %s done %.1fs\n',spec.id,name,toc(started));
    end
    if isfield(spec,'sampleTimes')
        A.sampleSnapshots=struct([]);
        indices=zeros(numel(spec.sampleTimes),1);
        for k=1:numel(spec.sampleTimes)
            [~,indices(k)]=min(abs(R.Iabs_physical.t-spec.sampleTimes(k)));
        end
        if ~isempty(indices)
            A.sampleSnapshots=nativeSnapshot(R,indices);
            for k=1:numel(indices)
                A.sampleSnapshots(k).requestedTime_s=spec.sampleTimes(k);
                A.sampleSnapshots(k).sampleSelection='nearest_native_physical_sample';
            end
        end
    end
    fprintf('SNAPSHOTS %s %.1fs\n',spec.id,toc(started));
    for name={'d','q'}
        key=name{1};raw=R.(['PI_' key '_raw']);lim=align(R.(['PI_' key '_limited']),raw.t);
        mask=abs(raw.y-lim)>1e-3;
        A.saturation.(key)=durations(raw.t,mask);
        A.saturation.([key '_positive'])=durations(raw.t,(raw.y-lim)>1e-3);
        A.saturation.([key '_negative'])=durations(raw.t,(raw.y-lim)<-1e-3);
        er=R.(['error_' key]);A.tracking.([key '_over_100A'])=durations(er.t,abs(er.y)>100);
        A.tracking.([key '_over_10A'])=durations(er.t,abs(er.y)>10);
    end
    A.currentOver441=durations(tn,R.Iabs_physical.y>1.05*P.Is_max);
    A.currentOver420=durations(tn,R.Iabs_physical.y>P.Is_max);
    A.qReferenceLimited=durations(R.Iqreq.t,abs(R.Iqreq.y-align(R.Iq_request,R.Iqreq.t))>1e-6);
    A.negativeIq=durations(R.Iq_physical.t,R.Iq_physical.y< -1);
    A.dutyViolationMax=max(R.duty_violation.y);
    names=fieldnames(R);A.sampleCounts=struct();
    t=(0:0.00025:stopTime)';traces=struct(); %#ok<NASGU>
    for k=1:numel(names)
        name=names{k};s=R.(name);A.sampleCounts.(name)=numel(s.t);
        assert(all(isfinite(s.t)) && all(isfinite(s.y),'all'),'qstest:finite','Nonfinite %s',name);
        traces.(name)=compact(s,t,0.00025);
    end
    unitsNote='SI; power W; flux Wb; torque Nm; plots are compact bins, metrics from native logs'; %#ok<NASGU>
    save(fullfile(outdir,'curves.mat'),'t','traces','unitsNote','-v7');
    fprintf('COMPACT %s %.1fs\n',spec.id,toc(started));
    clear R traces
    A.compactBytes=dir(fullfile(outdir,'curves.mat')).bytes;
    jsonfile(fullfile(outdir,'summary.json'),A);
    fprintf('DONE %s %.1fs\n',spec.id,toc(started));
    fprintf('QSTEST %s complete %.1fs: Ipeak %.6fA, Tcheck %.5gNm, compact %.2fMB\n', ...
        spec.id,elapsed,A.nativePeakCurrent,A.nativeTorqueReconstructionResidual,A.compactBytes/1e6);
catch err
    failure=struct('id',spec.id,'status','failed','elapsed_s',toc(started), ...
        'identifier',err.identifier,'message',err.message,'report',getReport(err,'extended','hyperlinks','off'));
    jsonfile(fullfile(outdir,'failure.json'),failure);
    rethrow(err)
end
end

function windows=metricWindows(spec,stopTime)
assert(isfinite(stopTime) && stopTime>0,'qstest:stopTime','Expected a positive numeric StopTime.');
if isfield(spec,'metricWindows')
    requested=spec.metricWindows;
    assert(isstruct(requested) && ~isempty(requested) && ...
        all(isfield(requested,{'name','from_s','to_s'})), ...
        'qstest:windows','metricWindows must contain name/from_s/to_s.');
    windows=cell(numel(requested),3);
    for k=1:numel(requested)
        windows(k,:)={char(requested(k).name),requested(k).from_s,requested(k).to_s};
    end
else
    windows={'all',0,stopTime;'after_start',.1,stopTime; ...
        'hold104',.8,.98;'hold512',1.3,1.48;'hold832',1.8,1.98;'hold50',2.3,2.48; ...
        'ramp104',.1,.5;'ramp512',1,1.05;'ramp832',1.5,1.6;'decel',2,2.1};
    for k=1:size(windows,1),windows{k,3}=min(windows{k,3},stopTime);end
end
for k=1:size(windows,1)
    name=windows{k,1};lo=windows{k,2};hi=windows{k,3};
    assert(isvarname(name),'qstest:windowName','Window name must be a MATLAB identifier.');
    assert(isnumeric(lo) && isnumeric(hi) && isscalar(lo) && isscalar(hi) && ...
        isfinite(lo) && isfinite(hi) && 0<=lo && lo<hi && hi<=stopTime, ...
        'qstest:windowBounds','Window %s must satisfy 0 <= from_s < to_s <= StopTime.',name);
end
assert(numel(unique(windows(:,1)))==size(windows,1), ...
    'qstest:windowName','Window names must be unique.');
end

function p=atPeakCurrent(R,lo,hi)
% Find the first maximum among physical native samples INSIDE the window.
% No peak is inferred from compact envelopes or resampled dq currents.
s=R.Iabs_physical;indices=find(s.t>=lo & s.t<=hi);
assert(~isempty(indices),'qstest:window','No native current sample in requested window.');
[~,j]=max(s.y(indices));index=indices(j);
p=nativeSnapshot(R,index);
end

function p=nativeSnapshot(R,index)
% Align every signal once for all requested native indices. Scalar calls
% (window peaks) preserve the same output schema.
index=index(:);s=R.Iabs_physical;time=s.t(index);
values=struct('Iabs_physical',s.y(index));
methods=struct('Iabs_physical','native_sample');
for name={'Id_physical','Iq_physical','error_d_physical','error_q_physical','speed'}
    key=name{1};values.(key)=align(R.(key),time,'linear');
    methods.(key)='linear';
end
names={'Id','Iq','Idref','Iqref','Iqreq','Idreq','Iq_request','Iq_curLim', ...
    'Iq_voltLim','IqLim','Ud','Uq','Ufw','Ulim','FF_raw','FF_applied', ...
    'trim','trim_state','psi_cmd','psi_sum','psi_min','e_norm','Psi_used','Lq_used', ...
    'PI_d_raw','PI_q_raw','PI_d_limited','PI_q_limited','integrator_d','integrator_q', ...
    'Ud_decoupling','Uq_decoupling','Uabs','Uabs_raw','Uq_limit','Iref_abs', ...
    'PI_d_clipping','PI_q_clipping','PI_d_saturated','PI_q_saturated'};
for k=1:numel(names)
    key=names{k};values.(key)=align(R.(key),time,'previous');
    methods.(key)='previous_hold';
end
meaning=struct('Iq_voltLim','Divide4 output, before Gain15; gain in configuration.json', ...
    'Ulim','VectorBase/Gain d-axis limit; not total voltage-circle radius', ...
    'PI_clipping','raw minus limited PI output', ...
    'PI_saturated','1 when abs(raw minus limited PI output) > 0.001 V');
p=repmat(struct('time_s',0,'nativeSampleIndex',0, ...
    'alignmentMethods',methods,'signalMeaning',meaning),numel(index),1);
names=fieldnames(values);
for j=1:numel(index)
    p(j).time_s=time(j);p(j).nativeSampleIndex=index(j);
    for k=1:numel(names)
        key=names{k};data=values.(key);p(j).(key)=data(j,:);
    end
end
end

function a=antiwindupStats(R,axis,lo,hi,cfg)
% Diagnostics only: timing/sign conventions are reported, never called passed.
s=R.(['integrator_' axis]);err=R.(['error_' axis]);
clip=R.(['PI_' axis '_clipping']);Ts=cfg.Ts_value;Ki=cfg.I_value;
[t,ix]=unique(s.t,'last');x=s.y(ix);nativeDt=diff(t);
nativeIn=t(1:end-1)>=lo & t(2:end)<=hi;
a=struct('Ki',Ki,'nominalTs_s',Ts,'integratorMethod',cfg.IntegratorMethod, ...
    'configuredAntiWindupMode',cfg.AntiWindupMode, ...
    'prediction','delta_x_expected = -Ki * (actual_minus_reference_error) * Ts', ...
    'interpretation','Quantitative diagnostics; no clamping pass/fail asserted', ...
    'initial',align(s,lo,'previous'),'final',align(s,hi,'previous'), ...
    'nativeState',windowStats(s,lo,hi),'nativeStep_s',arrayStats(nativeDt(nativeIn)), ...
    'duplicateTimeSamplesRemoved',numel(s.t)-numel(t));
tol=max(1e-12,Ts*1e-5);
a.nativeStepCountNearTs=sum(nativeIn & abs(nativeDt-Ts)<=tol);
a.nativeStepCountNearHalfTs=sum(nativeIn & abs(nativeDt-Ts/2)<=tol);
a.nativeStepCountOther=sum(nativeIn & abs(nativeDt-Ts)>tol & abs(nativeDt-Ts/2)>tol);
% If a logger records an intermediate held value at Ts/2, compare only
% actual samples on the original Ts lattice; do not differentiate repeats.
onTick=abs((t-t(1))/Ts-round((t-t(1))/Ts))<=tol/Ts;
t=t(onTick);x=x(onTick);dt=diff(t);
use=t(1:end-1)>=lo & t(2:end)<=hi & abs(dt-Ts)<=tol;
ts=t(1:end-1);ts=ts(use);x0=x(1:end-1);x0=x0(use);
x1=x(2:end);x1=x1(use);dx=x1-x0;
a.comparedStepCount=numel(dx);
a.stateGrid='Native samples on t_first + integer*Ts; consecutive Ts steps wholly inside window';
if isempty(dx),return;end
e=align(err,ts,'previous');gap=align(clip,ts,'previous');
ideal=-Ki*e*Ts;
sat=abs(gap)>1e-3;deepening=sat & gap.*(-e)>0;
zeroTolerance=1e-8;
a.zeroStepTolerance=zeroTolerance;
a.deltaState=arrayStats(dx);
a.saturatedStepCount=sum(sat);
a.deepeningSaturationStepCount=sum(deepening);
a.deepeningSaturationNearZeroStepCount=sum(deepening & abs(dx)<=zeroTolerance);
a.deepeningSaturationDelta=arrayStats(dx(deepening));
a.unsaturatedDelta=arrayStats(dx(~sat));
for shift=-1:1
    if shift<0,key='previous_error';elseif shift>0,key='next_error';else,key='current_error';end
    shiftedError=align(err,ts+shift*Ts,'previous');
    residual=dx-(-Ki*shiftedError*Ts);
    a.idealStepResidual.(key)=arrayStats(residual);
    a.unsaturatedIdealStepResidual.(key)=arrayStats(residual(~sat));
end
labels={'deepening_saturation','unsaturated','saturation_not_deepening'};
masks={deepening,~sat,sat & ~deepening};
for k=1:numel(labels)
    j=find(masks{k},1,'first');
    if isempty(j),continue;end
    a.examples.(labels{k})=struct('time_s',ts(j),'nextTime_s',ts(j)+Ts, ...
        'integratorStart',x0(j),'integratorEnd',x1(j),'deltaIntegrator',dx(j), ...
        'errorActualMinusReference',e(j),'rawMinusLimited',gap(j), ...
        'idealDeltaCurrentError',ideal(j),'residualCurrentError',dx(j)-ideal(j), ...
        'nearZeroStep',abs(dx(j))<=zeroTolerance);
end
end

function a=arrayStats(y)
y=y(:);a=struct('count',numel(y));
if isempty(y),a.min=[];a.max=[];a.maxAbs=[];a.mean=[];a.rms=[];return;end
a.min=min(y);a.max=max(y);a.maxAbs=max(abs(y));a.mean=mean(y);a.rms=sqrt(mean(y.^2));
end

function C=configuration(m)
ws=get_param(m,'ModelWorkspace');v=whos(ws);C=struct('workspace',struct());
for k=1:numel(v)
    x=ws.getVariable(v(k).name);
    if isnumeric(x)||islogical(x)||ischar(x),C.workspace.(v(k).name)=x;end
end
for key={'Solver','SolverType','FixedStep','MaxStep','RelTol','AbsTol','SimulationMode','StartTime','StopTime'}
    C.solver.(key{1})=get_param(m,key{1});
end
pc=get_param([m '/Simulink-PS Converter1'],'PortConnectivity');b=getfullname(pc(1).SrcBlock);
C.profile=struct('path',extractAfter(b,[m '/']),'time',get_param(b,'BreakpointsForDimension1'),'values',get_param(b,'Table'));
C.qRequest=get_param([m '/Constant22'],'Value');
C.Kpsi=get_param([m '/Constant17'],'Value');C.limitGain=get_param([m '/Gain11'],'Gain');
C.ffGain=get_param([m '/Constant24'],'Value');
C.qVoltageGain=get_param([m '/Gain15'],'Gain');
C.dVoltageMarginGain=get_param([m '/VectorBase/Gain1'],'Gain');
for axis={'d','q'}
    key=axis{1};number=3+strcmp(key,'q');
    block=sprintf('%s/VectorBase/PID Controller%d',m,number);
    gainExpression=get_param(block,'I');sampleExpression=get_param(block,'SampleTime');
    C.currentPI.(key)=struct('IExpression',gainExpression,'I_value',ws.evalin(gainExpression), ...
        'SampleTime',sampleExpression,'Ts_value',ws.evalin(sampleExpression), ...
        'IntegratorMethod',get_param(block,'IntegratorMethod'), ...
        'AntiWindupMode',get_param(block,'AntiWindupMode'));
end
for pair={'Manual Switch','Manual Switch1','Manual Switch2'}
    C.selection.(matlab.lang.makeValidName(pair{1}))=get_param([m '/' pair{1}],'CurrentSetting');
end
C.timing=struct();
for name={'sat_signed1','sat_signed2','sat_signed3','sat_signed5','SVPWM1','fw_trim'}
    b=[m '/' name{1}];C.timing.(name{1})=get_param(b,'SystemSampleTime');
end
C.filters=struct();
for n=[1,3,4,5,7,9]
    b=sprintf('%s/Low-Pass Filter (Discrete or Continuous)%d',m,n);
    C.filters.(sprintf('LPF%d',n))=struct('T',get_param(b,'T'),'Ts',get_param(b,'Ts'));
end
end

function f=modeFlags(mode)
switch mode
    case 'C',f=[0 0];
    case 'E',f=[1 1];
    case 'PsiE_LqC',f=[1 0];
    case 'PsiC_LqE',f=[0 1];
    otherwise,error('qstest:mode','Unknown parameterMode %s',mode);
end
end

function observeTag(m,tag,name)
add_block('simulink/Signal Routing/From',[m '/qstest_' name '_from'],'GotoTag',tag);
add_block('simulink/Math Operations/Gain',[m '/qstest_' name],'Gain','1');
add_block('simulink/Sinks/Terminator',[m '/qstest_' name '_sink']);
add_line(m,['qstest_' name '_from/1'],['qstest_' name '/1']);
add_line(m,['qstest_' name '/1'],['qstest_' name '_sink/1']);
end

function s=series(t,y)
t=double(t(:));y=double(squeeze(y));
if numel(t)==1,y=reshape(y,1,[]);
elseif size(y,1)==numel(t),y=reshape(y,numel(t),[]);
elseif size(y,2)==numel(t),y=y.';
else,error('qstest:shape','Time/data shape mismatch.');end
assert(all(diff(t)>=0),'qstest:time','Unsorted time.');
s=struct('t',t,'y',y);
end

function y=align(s,t,method)
if nargin<3,method='previous';end
[u,ix]=unique(s.t,'last');
if numel(u)==1,y=repmat(s.y(ix,:),numel(t),1);return;end
y=interp1(u,s.y(ix,:),t,method,'extrap');
end

function v=windowStats(s,lo,hi)
mask=s.t>=lo & s.t<=hi;t=s.t(mask);y=s.y(mask,:);
assert(~isempty(t),'qstest:window','No samples in requested window.');
if t(1)>lo,t=[lo;t];y=[align(s,lo,'linear');y];end
if t(end)<hi,t=[t;hi];y=[y;align(s,hi,'linear')];end
dur=hi-lo;
if dur>0
    integral=trapz(t,y);mu=integral/dur;
    rms=sqrt(max(0,trapz(t,y.^2)/dur));
    ac=sqrt(max(0,trapz(t,(y-mu).^2)/dur));
else,integral=zeros(1,size(y,2));mu=y(1,:);rms=abs(mu);ac=zeros(size(mu));end
v=struct('min',min(y,[],1),'max',max(y,[],1),'maxAbs',max(abs(y),[],1), ...
    'mean',mu,'rms',rms,'rmsAc',ac,'integral',integral,'pp',max(y,[],1)-min(y,[],1));
end

function d=durations(t,mask)
mask=logical(mask(:));t=t(:);dt=[diff(t);0];
edges=diff([false;mask;false]);starts=find(edges==1);ends=find(edges==-1)-1;
intervals=zeros(numel(starts),3);
for k=1:numel(starts)
    a=starts(k);b=ends(k);stop=t(min(b+1,numel(t)));
    intervals(k,:)=[t(a),stop,stop-t(a)];
end
if isempty(intervals),longest=0;else,longest=max(intervals(:,3));end
d=struct('total_s',sum(dt(mask)),'longest_s',longest,'count',numel(starts), ...
    'longer20ms_count',sum(intervals(:,3)>.02));
% Keep only material episodes; no hundreds-of-thousands-entry JSON log.
q=intervals(:,3)>=.001;
d.intervals_ge_1ms=intervals(q,:);
end

function c=compact(s,t,step)
n=numel(t);c.y=single(align(s,t));
idx=min(n,max(1,floor((s.t+1e-12)/step)+1));
width=size(s.y,2);
c.min=zeros(n,width,'single');c.max=c.min;c.mean=c.min;c.rms=c.min;
counts=accumarray(idx,1,[n 1],@sum,0);
for j=1:width
    y=s.y(:,j);
    mn=accumarray(idx,y,[n 1],@min,NaN);mx=accumarray(idx,y,[n 1],@max,NaN);
    mu=accumarray(idx,y,[n 1],@sum,0)./max(counts,1);
    rms=sqrt(accumarray(idx,y.^2,[n 1],@sum,0)./max(counts,1));
    empty=counts==0;mn(empty)=c.y(empty,j);mx(empty)=c.y(empty,j);
    mu(empty)=c.y(empty,j);rms(empty)=abs(c.y(empty,j));
    c.min(:,j)=single(mn);c.max(:,j)=single(mx);c.mean(:,j)=single(mu);c.rms(:,j)=single(rms);
end
% Bin mean/rms above are sample-weighted for plotting only. Window metrics
% use native time-weighted integration and are written to summary.json.
end

function jsonfile(path,value)
fid=fopen(path,'w');assert(fid>=0);cleanup=onCleanup(@() fclose(fid)); %#ok<NASGU>
fprintf(fid,'%s\n',jsonencode(value,PrettyPrint=true));
end
