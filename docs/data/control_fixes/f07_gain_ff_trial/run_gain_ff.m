function run_gain_ff(idPattern,lane,manifestPath)
% Run F07 flux integrator / feedforward experiments on separate drive copies.
here=fileparts(mfilename('fullpath'));
root=fileparts(fileparts(fileparts(fileparts(here))));
work=fullfile(root,'tmp','f07_gain_ff_trial');
if nargin<1, idPattern='.*';end
if nargin<2, lane='All';end
if nargin<3, manifestPath=fullfile(here,'manifest.json');end
addpath(fullfile(here,'..','qs_validation_20261119'));
trial.workFolder=work;
trial.configure=@configure;
trial.verify=@verify;
trial.signals={'From58',1,'ffRaw';'Product1',1,'ffApplied';'Manual Switch1',1,'ffScale'; ...
    'Constant17',1,'kApplied';'fw_trim',1,'trimUsed';'Max1',1,'fluxMin'; ...
    'Constant16',1,'fluxMax';'Sum6',1,'ffPlusTrim';'Sum3',1,'fwErrorRaw'; ...
    sprintf('Low-Pass Filter\n(Discrete or Continuous)1'),1,'fwError'; ...
    'VectorBase',7,'angle'};
run_validation('F07',idPattern,lane,manifestPath,trial);
end

function cfg=configure(model,c,cfg)
ws=get_param(model,'ModelWorkspace');
validateattributes(c.Kpsi,{'numeric'},{'real','scalar','finite','nonnegative'});
validateattributes(c.ffGain,{'numeric'},{'real','scalar','finite','nonnegative'});
k=[model '/Constant17']; factor=[model '/Constant24']; sw=[model '/Manual Switch1'];
assert(ws.evalin(get_param([model '/Constant23'],'Value'))==0);
set_param(k,'Value',num2str(c.Kpsi,17));
set_param(factor,'Value',num2str(c.ffGain,17));
set_param(sw,'CurrentSetting',num2str(c.ffGain==0));
cfg.Kpsi=ws.evalin(get_param(k,'Value'));
cfg.ffSwitch=get_param(sw,'CurrentSetting');
cfg.ffCoefficient=ws.evalin(get_param(factor,'Value'));
cfg.dtFOC=ws.getVariable('FocDiscrTime');
assert(cfg.Kpsi==c.Kpsi && cfg.ffCoefficient==c.ffGain && strcmp(cfg.ffSwitch,num2str(c.ffGain==0)));
end

function r=verify(r,c,cfg)
for name={'ffRaw','ffApplied','trimUsed','fwErrorRaw','fwError','angle','fluxMin','fluxMax','abc'}
    assert(isfield(r,name{1}) && all(isfinite(r.(name{1})),'all'),['Missing diagnostic signal ' name{1}]);
end
if isfield(r,'ffScale')
    assert(all(abs(double(r.ffScale)-c.ffGain)<1e-6));
end
if isfield(r,'kApplied')
    assert(all(abs(double(r.kApplied)-c.Kpsi)<1e-6));
end
r.dtFOC=cfg.dtFOC;
r.ffResidual_Wb=max(abs(double(r.ffApplied)-c.ffGain*double(r.ffRaw)));
r.trimResidual_Wb=max(abs(double(r.cmd)-double(r.trimUsed)-double(r.ffApplied)));
assert(r.ffResidual_Wb<1e-6 && r.trimResidual_Wb<1e-6);
% The old state is emitted at k. Its successor is the projected command
% integrated at k, less that same sample's feedforward.
expected=min(max(double(r.cmd)+cfg.dtFOC*c.Kpsi*double(r.enorm),double(r.fluxMin)),double(r.fluxMax))-double(r.ffApplied);
r.integratorResidual_Wb=max(abs(double(r.trim(2:end))-expected(1:end-1)));
assert(max(abs(diff(r.t)-cfg.dtFOC))<1e-9 && r.integratorResidual_Wb<2e-6, ...
    'Logged integrator trajectory disagrees with the effective gain and FF.');
end
