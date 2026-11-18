function run_qs2_rates_case(runRoot, sourceModel, caseName)
% Parameter-only bandwidth/timing experiments on an immutable QS2 snapshot.
% Each case starts from the same source, preserves embedded function code,
% and exports its actual compiled configuration before simulation.
runRoot=char(java.io.File(runRoot).getCanonicalPath());
sourceModel=char(java.io.File(sourceModel).getCanonicalPath());
sourceHash=fwl_sha256(sourceModel);
out=fullfile(runRoot,caseName); if ~isfolder(out),mkdir(out);end
assert(~isfile(fullfile(out,['aug_' caseName '.mat'])),'Results already exist.');
copy=fullfile(out,['source_' caseName '.slx']);copyfile(sourceModel,copy);
[~,m]=fileparts(copy);load_system(copy);
closeModel=onCleanup(@() close_system(m,0));
ws=get_param(m,'ModelWorkspace');
changes=struct('sourceSha256',sourceHash,'caseName',caseName,'workspace',struct(),'blocks',{{}});
switch caseName
    case 'bw3000'
        ws.assignin('piBandwidth',3000);changes.workspace.piBandwidth=3000;
    case 'numerics'
        set_param(m,'MaxStep','2.5e-6','RelTol','1e-5','AbsTol','1e-7');
        changes.solver=struct('MaxStep',2.5e-6,'RelTol',1e-5,'AbsTol',1e-7);
    case 'fs24000'
        % Change sampling, not physical filter bandwidths. Preserve all
        % outer filter time constants and slower auxiliary task periods.
        blocks=find_system(m,'LookUnderMasks','none','Type','Block');
        for k=1:numel(blocks)
            b=blocks{k};dp=get_param(b,'DialogParameters');
            if ~isstruct(dp),continue;end
            for key={'T','Denominator'}
                name=key{1};
                if isfield(dp,name)
                    expression=get_param(b,name);
                    if contains(expression,'FocDiscrTime')
                        value=mat2str(ws.evalin(expression),17);
                        set_param(b,name,value);
                        changes.blocks{end+1}=struct('path',extractAfter(b,[m '/']), ...
                            'parameter',name,'old',expression,'new',value);
                    end
                end
            end
        end
        for name={'sat_signed1','sat_signed2','sat_signed5'}
            b=[m '/' name{1}];old=get_param(b,'SystemSampleTime');
            value=mat2str(ws.evalin(old),17);set_param(b,'SystemSampleTime',value);
            changes.blocks{end+1}=struct('path',name{1},'parameter','SystemSampleTime','old',old,'new',value);
        end
        ws.assignin('FocDiscrTime',1/24000);changes.workspace.FocDiscrTime=1/24000;
    case 'fw1'
        set_param([m '/Constant17'],'Value','1');
        changes.blocks={struct('path','Constant17','parameter','Value','old','2.5','new','1')};
    case 'aux_sync'
        for name={'sat_signed1','sat_signed2','sat_signed5'}
            set_param([m '/' name{1}],'SystemSampleTime','FocDiscrTime');
            changes.blocks{end+1}=struct('path',name{1},'parameter','SystemSampleTime', ...
                'old','FocDiscrTime*10','new','FocDiscrTime');
        end
    case 'coordinated'
        ws.assignin('piBandwidth',3000);changes.workspace.piBandwidth=3000;
        % Physical time constants are independent of the interrupt period.
        for pair={1,10/12000;4,10/12000;5,20/12000;7,20000/12000;8,100/12000;9,200/12000}'
            n=pair{1};value=mat2str(pair{2},17);
            b=sprintf('%s/Low-Pass Filter (Discrete or Continuous)%d',m,n);
            old=get_param(b,'T');set_param(b,'T',value);
            changes.blocks{end+1}=struct('path',extractAfter(b,[m '/']),'parameter','T','old',old,'new',value);
        end
        for name={'sat_signed1','sat_signed2','sat_signed5'}
            set_param([m '/' name{1}],'SystemSampleTime','FocDiscrTime');
            changes.blocks{end+1}=struct('path',name{1},'parameter','SystemSampleTime', ...
                'old','FocDiscrTime*10','new','FocDiscrTime');
        end
        set_param([m '/Idc_calc/Transfer Fcn6'],'Denominator','[0.0016666666666666667 1]');
        set_param([m '/SpeedController/Transfer Fcn'],'Denominator','[0.0008333333333333333 1]');
        set_param(m,'MaxStep','2.5e-6','RelTol','1e-5','AbsTol','1e-7');
        changes.solver=struct('MaxStep',2.5e-6,'RelTol',1e-5,'AbsTol',1e-7);
    otherwise
        error('Unknown case: %s',caseName);
end
save_system(m);clear closeModel;
fid=fopen(fullfile(out,'changes.json'),'w');assert(fid>=0);
fprintf(fid,'%s\n',jsonencode(changes,PrettyPrint=true));fclose(fid);
A=inspect_p0_model(copy,fullfile(out,'inspection'));
extra={'Subsystem4',1,'phase_voltage';'Subsystem4',2,'phase_current'; ...
    'Product5',1,'phase_voltage_source';'Product3',1,'P_mech_sensor'; ...
    'Idc_calc',2,'P_elec_calc';'PS-Simulink Converter1',1,'theta_mech'; ...
    'VectorBase',7,'theta_work';'VectorBase/UqLimiter/Sum4',1,'q_budget_square_raw'};
run_aug(caseName,A.stopTime,struct(),cell(0,3),1,out,copy,extra);
assert(strcmp(sourceHash,fwl_sha256(sourceModel)));
fprintf('QS2 rate case %s complete, original unchanged.\n',caseName);
end
