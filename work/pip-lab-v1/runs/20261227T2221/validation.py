"""Replay isolated study checks. Never import or write the running application."""
from pathlib import Path
import json,hashlib,sys,subprocess
HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
T=LAB/'teams'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def check(path,hashes):
    for k,v in hashes.items():
        f=path/k
        if f.resolve()!=f or not f.is_relative_to(path)or not f.is_file()or sha(f)!=v:raise ValueError(k)
    return len(hashes)
def main():
    if not __debug__ or sys.version_info[:2]!=(3,12):raise ValueError()
    root=T/'review_reasons'
    results={}
    for file in ['source_check','fixtures','challenge/check','pending_lab/confirmed','pending_lab/challenge/confirm']:
        p=root/(file+'.py')
        expected=root/(file+'.json')
        result=subprocess.run([sys.executable,'-I','-B','-S',str(p)],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=LAB.parents[1],timeout=25)
        if result.returncode or result.stderr or json.loads(expected.read_bytes())!=json.loads(result.stdout):raise ValueError(file+' replay')
        results[file]=sha(expected)
    d=T/'core_constraints'
    n=check(d,{filename:v for v,filename in (s.split('  ',1)for s in(d/'SHA256SUMS').read_text().splitlines())})
    obj=json.loads((d/'addendum.json').read_bytes())
    assert n>=12 and obj['total_paths_matched']==40 and obj['total_minima_matched']==8
    fresh=json.loads((T/'fresh_review/post/receipt.json').read_bytes())
    assert fresh['matching_scenarios']==224 and fresh['matching_sales_with_repetitions']==2585
    p=T/'low_turnover'
    tests=json.loads((p/'handoff.json').read_bytes())
    assert tests['repeat_hashes_match']
    m=check(p,tests['files'])
    evidence=T/'evidence_referee/Receipt.json'
    assert sha(evidence)=='2e235931e37032f007cc75e8dd4285de054c9c2a62049471bc872f0a36307641'
    k=check(LAB,json.loads(evidence.read_bytes())['files'])
    r=dict(evidence_referee=k,low_turnover=m,core_constraints=n,offline_checks=results,prior_paths=fresh['matching_scenarios'])
    b=(json.dumps(r,sort_keys=True,indent=2)+'\n').encode()
    dest=HERE/'checks.json'
    if not dest.exists() and sys.argv[1:]==['record']:
        with dest.open('xb')as stream:stream.write(b)
    assert dest.read_bytes()==b
    print('match',k,m,n,len(results),sha(dest))
if __name__=='__main__':main()
