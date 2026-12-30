"""Compare the frozen candidate readers and count rejected aggregate changes."""
from copy import deepcopy
from datetime import datetime, UTC
from pathlib import Path
import importlib.util as util
import json
import sys

HERE=Path(__file__).resolve().parent
spec=util.spec_from_file_location('endpoint_challenges',HERE/'endpoints.py')
ep=util.module_from_spec(spec)
spec.loader.exec_module(ep)
raw=ep.raw
assert sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and __debug__


def adverse(m):
    accepted=[]
    def trial(name, kind, changes):
        a=raw.sample()
        b=raw.sample(1000,5)
        expected=dict.fromkeys(m.KEYS,0)
        expected.update(starts=1,at_other=1)
        expected[kind]=1
        if kind=='exact':
            expected.update(same_input=1,not_larger_input=1,bounded=1,exact_guard=1)
        if kind=='unpriced':
            b=raw.edit(b,inner={'quote_full':False},top={'quote_coverage':False})
        if kind=='mistimed':
            b=raw.edit(b,inner={'exit_quote_at':raw.BASE+999.95})
        truth=m.measure([m.parse(d,raw.BASE) for d in (a,b)],lambda _: expected)
        false=deepcopy(truth)
        for field,items in changes.items():
            false[field].update(items)
        try:
            m.validate(false)
        except ValueError:
            return
        accepted.append(name)
    trial('extra_guard','exact',dict(scope=dict(guarded_rows=1,guarded_usable_rows=1)))
    trial('missing_bound','exact',dict(pairs=dict(bounded=0)))
    trial('unusable_but_mistimed','mistimed',dict(scope=dict(usable_rows=1,guarded_usable_rows=1)))
    trial('full_quantity_missing_but_usable','unpriced',dict(scope=dict(usable_rows=2,guarded_usable_rows=2)))
    return accepted


def build():
    study=raw.LAB/'watch_lots'
    report={}
    for name,fn in [('original',HERE/'First.py'),('second',HERE/'Revised.py'),
                    ('third',HERE/'third/match.py'),('current',study/'match.py')]:
        adapter,code=raw.adapter(fn)
        report[name]=dict(adapter=code,**raw.challenge(adapter),**ep.cases(adapter),
                          further_altered_accepted=adverse(adapter))
    for pinned,k in [('preflight1','original'),('preflight2','second')]:
        assert raw.digest((study/pinned/'match.py').read_bytes())==report[k]['adapter']
    assert raw.SEALED['plan']==raw.digest((HERE/'Plan.md').read_bytes())
    assert all(raw.digest((raw.COPIED/k).read_bytes())==v for k,v in raw.SEALED['sources'].items())
    current=report['current']
    checks=sum(current['cases'].values())+current['endpoint_cases']+5+4
    defects=sum(len(current[k]) for k in ('failures','endpoint_failures','altered_accepted','further_altered_accepted'))
    result=dict(python=sys.version.split()[0],source_files=len(raw.SEALED['sources']),checks=checks,
                current_failures=defects,tests=report,study_plan=raw.digest((study/'Plan.md').read_bytes()),
                methods={s:raw.digest((HERE/s).read_bytes()) for s in ['Seal.json','probe.py','endpoints.py','summary.py']})
    return result


if __name__=='__main__':
    result=build()
    print(json.dumps(result['tests']['current'],indent=2))
    if len(sys.argv)>1:
        assert sys.argv[1]=='verify' and result['current_failures']==0
        receipt=HERE/'Receipt.json'
        if receipt.exists():
            loaded=json.loads(receipt.read_bytes())
            stamp=loaded.pop('at')
            assert loaded==result
        else:
            with receipt.open('x',encoding='utf-8') as f:
                json.dump(dict(at=datetime.now(UTC).isoformat(),**result),f,sort_keys=True,indent=2)
        print('Verified',result['checks'],'synthetic assertions')
