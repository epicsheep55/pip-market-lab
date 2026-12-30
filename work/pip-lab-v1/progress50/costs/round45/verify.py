"""PIP-382. Rebuild, reconcile and check the sealed results without writing."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys


HERE=Path(__file__).resolve().parent
P=HERE.parents[1]
CHANGES=('25','27','29','31','35','37','41','43')
OWNERS={'impulse':'daily','reversal':'changes','breadth':'marks','churn':'drag',
        'efficiency':'fees','separation':'reconcile','range_room':'room',
        'distance':'reuse','critic':'challenge'}


def scalar(x):
    if type(x) is Decimal:
        assert x.is_finite()
        return format(x,'f')
    raise TypeError(type(x))


def encode(x):
    return (json.dumps(x,sort_keys=True,indent=2,default=scalar,allow_nan=False)+'\n').encode('ascii')


def digest(raw):
    return sha256(raw).hexdigest()


def manifest():
    if (len(sys.argv)!=1 or not __debug__ or sys.version_info[:2]!=(3,12)
            or not sys.flags.isolated or not sys.flags.no_site or not sys.dont_write_bytecode):
        raise SystemExit('Use Python 3.12 -B -I -S, no arguments')
    local=['Plan.md','compare.py','verify.py']
    local+=['%s/%s.py'%(k,v) for k,v in OWNERS.items()]
    local+=[k+'/Note.md' for k in ('distance','efficiency','churn')]
    names='''ops/Ninth.json ops/ninth.py source/Receipt.json source/Accounts.csv source/Sales.csv
        source/Plan.md source/costs.py evidence/round41/Cases.json evidence/calculator/calculate.py
        score.py continuation/day.py ideas/round35/reconcile.py ideas/round43/reconcile.py
        robustness/round43/Accounts.csv robustness/round43/Checks.json robustness/round44/Accounts.csv'''.split()
    for rule in CHANGES:
        prefix='ideas/round'+rule+'/'
        names += [prefix+name for name in ('Plan.md','Release.json','Agreement.json',
                                            'Accounts.csv','Sales.csv','critic/Sales.csv')]
        published=json.loads((P/prefix/'Release.json').read_bytes())['files']
        assert published['critic/Sales.csv']==digest((P/prefix/'critic/Sales.csv').read_bytes())
    for path,proof in [('37/critic','Scheduled.json'),('41/critic','Scheduled.json'),
                       ('43/breadth','Receipt.json'),('43/critic','Coverage.json')]:
        names+=['ideas/round'+path+'/'+f for f in ('Hours.csv',proof)]
    assert len(set(names))==len(names)
    sources={name:digest((P/name).read_bytes()) for name in names}
    assert sources['ops/Ninth.json']=='9a4ef0b4e93e197f31d48e90f6fd9f090d27238ed31a6a8afc474b982c3e4fa9'
    assert sources['ops/ninth.py']=='8142e2f32aa0a532ed077b4b59e0ffa59b09ea2f0234f9990fa2ae0f4d10ddf0'
    return encode(dict(method={name:digest((HERE/name).read_bytes()) for name in local},
                       archived=sources))


def build():
    seal=manifest()
    assert seal==(HERE/'Frozen.json').read_bytes()
    m={k:run_path(str(HERE/k/(v+'.py'))) for k,v in OWNERS.items()}
    lead=run_path(str(HERE/'compare.py'))
    tests={k:v['tests']() for k,v in m.items()}
    tests['lead']=lead['tests']()
    assert all(type(n) is int and n>0 for n in tests.values())
    print('Controls',sum(tests.values()),tests,flush=True)
    cases,report=lead['build'](P,m)
    assert report['independent']==72 and report['overall']['cases']==72
    report.update(frozen=digest(seal),per_case_sha256=digest(cases),tests=tests,
                  users_of_evidence=['historical research'],new_simulations=0)
    assert manifest()==seal
    return {'Cases.csv':cases,'Results.json':encode(report)}


if __name__=='__main__':
    for name,raw in build().items():
        assert raw==(HERE/name).read_bytes(),name
        print(name,digest(raw))
