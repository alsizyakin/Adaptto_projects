function run_qstest_batch(indices, runRoot)
% Execute explicitly specified factor cases on a frozen research snapshot.
if nargin<2,runRoot='tmp/qstest_factors_20261116';end
runRoot=char(java.io.File(runRoot).getCanonicalPath());
specification=jsondecode(fileread(fullfile(runRoot,'cases.json')));
source=fullfile(runRoot,'source_model.slx');
assert(strcmp(fwl_sha256(source),specification.sourceSha256));
assert(all(indices>=1 & indices<=numel(specification.cases)));
for ix=indices(:)'
    spec=specification.cases(ix);
    folder=fullfile(runRoot,spec.id);
    resultPath=fullfile(folder,'summary.json');
    if isfile(resultPath)
        prior=jsondecode(fileread(resultPath));
        if isfield(prior,'completed') && prior.completed
            fprintf('SKIP completed case %d %s\n',ix,spec.id);
            continue;
        end
    end
    fprintf('START CASE %d/%d %s %s\n',ix,numel(specification.cases),spec.id,datestr(now,30));
    try
        run_qstest_case(runRoot,source,spec);
    catch ME
        if ~isfolder(folder),mkdir(folder);end
        report=struct('id',spec.id,'completed',false,'errorIdentifier',ME.identifier, ...
            'errorMessage',ME.message,'errorReport',getReport(ME,'extended','hyperlinks','off'));
        fid=fopen(fullfile(folder,'failure.json'),'w');assert(fid>=0);
        fprintf(fid,'%s\n',jsonencode(report,PrettyPrint=true));fclose(fid);
        fprintf(2,'FAILED CASE %s: %s\n',spec.id,report.errorReport);
        rethrow(ME);
    end
    fprintf('FINISH CASE %d %s %s\n',ix,spec.id,datestr(now,30));
end
assert(strcmp(fwl_sha256(source),specification.sourceSha256));
fprintf('BATCH FINISHED %s\n',mat2str(indices));
end
