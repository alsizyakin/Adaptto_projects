function run_validation(version,idPattern,lane,manifestPath,trial)
% Run matched cases of the supplied manifest in an isolated copy of the drive.
% Execute from the project, e.g. run_validation('F06','.*','A').
if nargin<2, idPattern='.*'; end
if nargin<3, lane='A'; end
root=fileparts(fileparts(fileparts(fileparts(fileparts(mfilename('fullpath'))))));
work=fullfile(root,'tmp','qs_validation_20261119');
if nargin<5, trial=[]; end
if ~isempty(trial),work=trial.workFolder;end
if nargin<4, manifestPath=fullfile(work,'manifest.json'); end
manifestPath=char(java.io.File(manifestPath).getCanonicalPath());
cases=jsondecode(fileread(manifestPath));
use=arrayfun(@(c) strcmp(c.model,version) && ~isempty(regexp(c.id,idPattern,'once')),cases);
cases=cases(use); assert(~isempty(cases),'No matching cases.');
results=fullfile(work,'results');
folder=fullfile(work,['runner_' version '_' lane]);
if ~isfolder(folder), mkdir(folder); end
if ~isfolder(results), mkdir(results); end
file=['ideal_source_drive_Idff_aug_param_' version 'qs_test.slx'];
src=fullfile(work,'sources',file);
if ~isfile(src),src=fullfile(root,file);end
addpath(fullfile(root,'tools','fw_limiter'));
sha=fwl_sha256(src);
known=struct('F06','cc23c30ecfebe39cb8e49b3f4cacf8a66234b87ca5df5c3860033870f2753d73','F07','4dd7b5fe416ae3b2e6676265e5e3beeb26b8bdc8241940920cce4a729d5c90bd');
assert(strcmp(sha,known.(version)),'Saved source changed.');
model=['drv_' version '_' lane];
target=fullfile(folder,[model '.slx']);
copyfile(src,target);
assert(strcmp(sha,fwl_sha256(target)));
restore=onCleanup(@() cd(root));
cd(folder);Simulink.fileGenControl('set','CacheFolder',folder,'CodeGenFolder',folder,'createDir',true);
load_system(target);
closeM=onCleanup(@() close_system(model,0));
ws=get_param(model,'ModelWorkspace');
activeW=getfullname(get_param([model '/' sprintf('1-D Lookup\nTable4')],'Handle'));
qport=get_param([model '/Manual Switch3'],'PortConnectivity');activeQ=getfullname(qport(2).SrcBlock);
assert(strcmp(get_param([model '/Manual Switch3'],'CurrentSetting'),'0'));
wt=ws.evalin(get_param(activeW,'BreakpointsForDimension1'));wv=ws.evalin(get_param(activeW,'Table'));
qt=ws.evalin(get_param(activeQ,'rep_seq_t'));qv=ws.evalin(get_param(activeQ,'rep_seq_y'));
savedWT=get_param(activeW,'BreakpointsForDimension1');savedWV=get_param(activeW,'Table');
savedQT=get_param(activeQ,'rep_seq_t');savedQV=get_param(activeQ,'rep_seq_y');
extra={};
if ~isempty(trial),extra=trial.signals;end
signames=setupLogging(model,version,startsWith(lane,'Startup'),extra);
cfg=struct('sha',sha,'source',src,'speedPath',activeW,'qPath',activeQ, ...
    'Kpsi',ws.evalin(get_param([model '/Constant17'],'Value')), ...
    'Ld',ws.getVariable('Ld'),'Lq',ws.getVariable('Lq'),'Psi',ws.getVariable('Psi'), ...
    'Rs',ws.getVariable('Rs'),'mMaxCurrent',ws.getVariable('mMaxCurrent'),'Is_max',ws.getVariable('Is_max'),'PolePairs',ws.getVariable('PolePairs'));
if strcmp(version,'F06'), cfg.switch4=get_param([model '/Manual Switch4'],'CurrentSetting'); end
fprintf('CONFIG %s\n',jsonencode(cfg));
for k=1:length(cases)
    c=cases(k); output=fullfile(results,[c.id '.mat']);
    if isfile(output)
        if ~isempty(trial)
            previous=load(output,'caseJSON','configJSON');
            previousCfg=jsondecode(previous.configJSON);
            assert(isequal(jsondecode(previous.caseJSON),c) && strcmp(previousCfg.sha,sha), ...
                'A result with the same ID belongs to a different experiment.');
        end
        continue
    end
    fprintf('START %s\n',c.id); timer=tic;
    if c.saved
        set_param(activeW,'BreakpointsForDimension1',savedWT,'Table',savedWV);
        set_param(activeQ,'rep_seq_t',savedQT,'rep_seq_y',savedQV);
    else
        st=c.speed_t;sv=c.speed_v;it=c.q_t;iv=c.q_v;
        assert(it(end)>=c.stop-1e-9 && st(end)>=c.stop-1e-9);
        if it(end)<=c.stop+1e-9,it=[it(:);c.stop+1];iv=[iv(:);iv(end)];end
        % Fixed-size profile tables keep their representation constant across cases.
        [st,sv]=extendTable(st,sv,48);
        [it,iv]=extendTable(it,iv,64);
        set_param(activeW,'BreakpointsForDimension1',mat2str(st,17),'Table',mat2str(sv,17));
        set_param(activeQ,'rep_seq_t',mat2str(it,17),'rep_seq_y',mat2str(iv,17));
    end
    keys={'deltaPsi','deltaLd','deltaLq','deltaRs'};
    for j=1:numel(keys), ws.assignin(keys{j},c.errors(j));end
    ws.assignin('VDC',c.vdc);
    set_param([model '/Manual Switch'],'CurrentSetting',num2str(c.estimates(1)));
    set_param([model '/Manual Switch2'],'CurrentSetting',num2str(c.estimates(2)));
    caseCfg=cfg;
    if ~isempty(trial),caseCfg=trial.configure(model,c,caseCfg);end
    set_param(model,'StopTime',num2str(c.stop,17));
    save_system(model,target);
    out=sim(model,'ReturnWorkspaceOutputs','on');
    assert(abs(out.tout(end)-c.stop)<=1e-5+1e-10,'Simulation stopped early.');
    fprintf('SIMULATED %s %.1fs\n',c.id,toc(timer));
    result=extract(out,signames,c,wt,wv,qt,qv,~isempty(trial));
    if isfield(result,'vdc'),result.umax=result.vdc*single(cfg.mMaxCurrent/sqrt(3));end
    if ~isempty(trial),result=trial.verify(result,c,caseCfg);end
    result.configJSON=jsonencode(caseCfg);result.caseJSON=jsonencode(c);
    result.elapsed_s=toc(timer);
    pending=fullfile(folder,[c.id '.pending.mat']);
    save(pending,'-struct','result','-v7');movefile(pending,output);
    fprintf('DONE %s %.1fs Ipeak %.3f speedErr %.4g qErr %.4g\n',c.id,toc(timer),result.peakI,result.speedProfileError,result.qProfileError);
    clear result out
    Simulink.sdi.clear;
end
end

function [t,y]=extendTable(t,y,n)
t=t(:)';y=y(:)';
assert(length(t)==length(y) && numel(t)>=2 && all(diff(t)>0) && t(1)==0);
n=max(n,length(t));
% Insert collinear knots into the longest interval; keep the exact period.
while numel(t)<n
    [~,k]=max(diff(t));t=[t(1:k),.5*(t(k)+t(k+1)),t(k+1:end)]; ...
    y=[y(1:k),.5*(y(k)+y(k+1)),y(k+1:end)];
end
end

function spec=setupLogging(m,version,startup,extra)
lines=find_system(m,'FindAll','on','Type','line');
for idx=1:numel(lines)
    try, set_param(lines(idx),'DataLogging','off'); catch, end
end
scopes=find_system(m,'LookUnderMasks','all','BlockType','Scope');
for k=1:numel(scopes)
    try,set_param(scopes{k},'DataLogging','off');catch,end
end
set_param(m,'SaveOutput','off','SaveState','off','SaveFinalState','off','SaveTime','on', ...
    'TimeSaveName','tout','SignalLogging','on','SignalLoggingName','logsout','SimscapeLogType','none');
spec={sprintf('1-D Lookup\nTable4'),1,'wcmd';'Bus Selector',1,'id';'Bus Selector',2,'iq';'lim1',1,'idref';'lim',1,'iqref'; ...
    'VectorBase/Sum',1,'ed';'VectorBase/Sum1',1,'eq';'Subsystem4',2,'abc';'Subsystem4',1,'ull'; ...
    'PS-Simulink Converter2',1,'w';'PS-Simulink Converter3',1,'torque'; ...
    'VectorBase',3,'ud';'VectorBase',4,'uq';'VectorBase',8,'vdc';'VectorBase/UqLimiter',1,'bq'; ...
    'Manual Switch3',1,'qext';'fw_trim',2,'trim';'fw_trim',3,'cmd';'fw_trim',4,'enorm'; ...
    'VectorBase/Sum11',1,'qcomp';'Gain8',1,'ufw';'Manual Switch',1,'psi';'Manual Switch2',1,'lq'};
if strcmp(version,'F06')
    spec=[spec;{'VectorBase/PIq_local',2,'rawq';'VectorBase/PIq_local',1,'limitedq';'Manual Switch4',1,'selected'}];
else
    spec=[spec;{'VectorBase/PID Controller4/Sum/Sum_PI/Sum',1,'rawq';'VectorBase/PID Controller4',1,'limitedq'}];
end
if startup
    spec=[spec;{'SVPWM1',1,'da';'SVPWM1',2,'db';'SVPWM1',3,'dc';'SVPWM1',5,'pwmflag';'SVPWM1',6,'dutyviolation'}];
end
if ~isempty(extra),spec=[spec;extra];end
for k=1:size(spec,1)
    ph=get_param([m '/' spec{k,1}],'PortHandles');
    set_param(ph.Outport(spec{k,2}),'DataLogging','on','DataLoggingNameMode','Custom','DataLoggingName',spec{k,3}, ...
        'DataLoggingDecimateData','off','DataLoggingLimitDataPoints','off');
end
end

function d=extract(out,spec,c,wt,wv,qt,qv,savePhases)
logs=out.logsout;
available=logs.getElementNames;
base=logs.getElement('id').Values;
d=struct('t',base.Time(:));
for j=1:size(spec,1)
    name=spec{j,3};
    if ~any(strcmp(available,name)), fprintf('Signal optimized out: %s\n',name);continue; end
    s=logs.getElement(name).Values;
    y=squeeze(s.Data);st=s.Time(:);
    if size(y,1)~=length(st),y=y.';end
    if strcmp(name,'ull')
        magnitude=sqrt((2/9)*sum(y.^2,2));
        d.uterm=single(align(st,magnitude,d.t));d.nativePeakUTerm=max(magnitude);continue
    end
    if strcmp(name,'abc')
        if savePhases,d.abc=single(align(st,y,d.t));end
        iphys=sqrt((2/3)*sum(y.^2,2));[d.peakI,k]=max(iphys);d.nPeakTime=st(k);
        d.iphys=single(align(st,iphys,d.t));
        for threshold=[420 441]
            over=iphys(1:end-1)>threshold;
            edge=diff([false;over;false]);
            widths=st(find(edge==-1))-st(find(edge==1));
            d.(sprintf('nativeOver%dTotal',threshold))=sum(widths);
            d.(sprintf('nativeOver%dLongest',threshold))=max([0;widths]);
        end
        continue
    end
    d.(name)=single(align(st,y,d.t));
end
for a={'d','q'}
    axis=a{1};ref=['i' axis 'ref'];reconstructed=d.(['i' axis])+d.(['e' axis]);
    if isfield(d,ref)
        assert(max(abs(d.(ref)-reconstructed))<2e-3,'Current reference wiring mismatch.');
    else
        d.(ref)=reconstructed;
    end
end
if ~isfield(d,'qext')
    error('Missing external q registration.');
end
if isfield(d,'rawq'),d.uqreq=d.rawq+d.qcomp;end
d.umag=hypot(d.ud,d.uq);
required={'id','iq','idref','iqref','w','qext','torque','ud','uq','iphys','bq','trim','cmd','enorm'};
for j=1:numel(required)
    assert(isfield(d,required{j}) && all(isfinite(d.(required{j}))),['Missing/nonfinite ' required{j}]);
end
if c.saved
    vmaxrate=max(abs(diff(wv)./diff(wt)));
    pw=interp1(wt,wv,d.t,'linear');pq=interp1(qt,qv,mod(d.t,qt(end)),'linear');
else
    vmaxrate=max(abs(diff(c.speed_v(:))./diff(c.speed_t(:))));
    pw=interp1(c.speed_t,c.speed_v,min(d.t,c.speed_t(end)),'linear');pq=interp1(c.q_t,c.q_v,min(d.t,c.q_t(end)),'linear');
end
d.speedProfileError=max(abs(double(d.w)-pw));d.qProfileError=max(abs(double(d.qext)-pq));
assert(all(isfinite([d.speedProfileError d.qProfileError])));
% The mechanical speed source has a 1 ms input filter. Verify the command and its lag separately.
d.speedCommandError=max(abs(double(d.wcmd)-pw));
assert(d.speedCommandError<0.1 && d.speedProfileError<.0012*vmaxrate+0.1 && d.qProfileError<0.2, ...
    'Unexpected profile: speed command %g, shaft %g, q %g',d.speedCommandError,d.speedProfileError,d.qProfileError);
end

function y=align(st,y,t)
if isequal(st,t),return;end
if isscalar(st),y=repmat(y(1),size(t));return;end
dt=st(2)-st(1);
if dt>0
    k=round(t/dt)+1;
    if max(k)<=numel(st) && all(abs(st(k)-t)<1e-10),y=y(k,:);return;end
end
y=interp1(st,y,t,'previous','extrap');
end
