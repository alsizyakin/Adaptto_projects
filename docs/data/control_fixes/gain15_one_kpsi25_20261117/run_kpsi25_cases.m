function run_kpsi25_cases(indices)
root=char(java.io.File('tmp/gain15_one_kpsi25_20261117').getCanonicalPath());
p=jsondecode(fileread(fullfile(root,'preparation.json')));source=fullfile(root,'source_kpsi25.slx');
assert(strcmp(fwl_sha256(source),p.modifiedSourceSha256));
if nargin<1,indices=1:numel(p.cases);end
for n=indices
 spec=p.cases(n);fprintf('START %s FFenabled=%d %s\n',spec.id,spec.ffEnabled,datestr(now,30));
 run_qstest_case(root,source,spec);
 fprintf('FINISH %s %s\n',spec.id,datestr(now,30));
end
assert(strcmp(fwl_sha256(source),p.modifiedSourceSha256));
end
