"""Compare all cases byte-for-value and check the exact local thresholds."""
from pathlib import Path
from hashlib import sha256
import json
import sys

HERE=Path(__file__).resolve().parent
base='d772bef7b90bf22aedaa438c5f813b3311f6ec17d2dac305d897ce4909dab173'
def sha(f):
    return sha256(f.read_bytes()).hexdigest()
def get(f,h):
    assert sha(f)==h
    return json.loads(f.read_bytes())
def check(expected,actual):
    assert type(expected)==type(actual)
    if isinstance(actual,dict):
        assert expected.keys()==actual.keys()
        return sum(check(expected[k],v) for k,v in actual.items())
    if isinstance(actual,list):
        assert len(actual)==len(expected)
        return sum(check(a,b) for a,b in zip(expected,actual,strict=True))
    assert expected==actual
    return 1
def main():
    assert __debug__
    rel,h=sys.argv[1:]
    branch=HERE.parent/'teams'/'fee_message_check'
    p=(branch/rel).resolve()
    assert p.is_relative_to(branch.resolve()) and not p.is_symlink() and p.suffix=='.json'
    fact=get(HERE/'Cases.json',base)
    assert sha(HERE/'study.py')==fact['implementation'] and sha(HERE/'Plan.md')==fact['plan']
    assert sha(HERE.parent.parent.parent/'outputs'/'Pip-Day'/'Costs.html')==fact['page']
    reverse=get(p,h)
    a=fact['rows']
    b=reverse['rows'] if 'rows' in reverse else reverse
    matches=check(a,b)
    probes=0
    for k,v in a.items():
        proposal,setup,entry,exit=k.split('_')
        p=v['p']
        assert p<=int(proposal)
        total2=v['setup2']+(int(entry)+int(exit))*12//100
        def at(m,r):
            return 2*(p*(10000+m)*(10000-r)//100000000-p)-total2
        if v['blocked']:
            assert v['minbp'] is v['lastbp'] is v['net2'] is None
            continue
        first=next(m for m in range(2501) if at(m,0)>0)
        valid=max((r for r in range(10001) if at(70,r)>0),default=None)
        assert (first,valid)==(v['minbp'],v['lastbp'])
        assert [at(70,r) for r in fact['haircuts']]==v['net2']
        probes+=10001+first+1
    release=dict(source=base,alternative=h,file=rel,implementation=sha(Path(__file__)),
        checks=matches,grid_points=probes,rows=len(a),blocked=sum(v['blocked'] for v in a.values()),
        exact=True,calculator=fact['page'])
    output=HERE/'Compared.json'
    b=(json.dumps(release,sort_keys=True,indent=2)+'\n').encode()
    if not output.exists():
        with output.open('xb') as file:
            file.write(b)
    assert output.read_bytes()==b
    print(sha(output),matches,probes)
if __name__=='__main__':
    main()
