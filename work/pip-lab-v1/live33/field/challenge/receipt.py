"""Check operator receipts and static deployment scope. No app or live state access."""
from pathlib import Path
from hashlib import sha256
from copy import deepcopy
import ast,json
HOME=Path(__file__).resolve().parent
BASE=HOME.parents[1]
OP=BASE/'operator'
PINS={
    'deploy_files3.py':'0538462e4c81738595d9dad188557279cd3c42c2f44371649936f462428e0686',
    'switch4.py':'88f605a749dce4938dd84b5d90103228597b8ef4d1bb26278b91a80cd91a75f8',
    'Baseline.json':'0fb7893892e0d3537234b1f094945bd8233d3eeb32f0d369352fa7c7b8c56fae',
    'trial02.json':'b730ee2beff8ba2f4b5ef48ea1a803f35bfad87aac26382e8862853cbb57bed0',
    'installed.json':'be10f8727ba692b7e2cc0cd337808e49437b19e39f19127da7fdbd4020b8e6c0',
    'ready.json':'6cedb76daab5af1edcda971cf12a08637c4fcc6ad728be8a058e3c1318509ac3',
    'First.json':'ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517',
    'tests02.json':'8b04e7f4e4f560a6c8432770a46696d723e88b65a8dc69b86ef8ad36c614a1d1',
    'Protocol.md':'61eb388cdeaec367de75960377f157871f7130e99923db1ffab619eb96a9a6eb'}
def read(k):
    raw=(OP/k).read_bytes()
    assert sha256(raw).hexdigest()==PINS[k],k
    return raw

def authority():
    initial=(BASE/'release_copy/Original.json').read_bytes()
    assert sha256(initial).hexdigest()=='6a52c18cf52d53502075968a3ca39a9af1532c129221394dd08c49ad6a3aefb8'
    reviewed=json.loads(initial)['membership']
    baseline,new=(json.loads(read(n)) for n in ('Baseline.json','trial02.json'))
    code=ast.parse(read('deploy_files3.py'))
    files,=[ast.literal_eval(n.value) for n in code.body if isinstance(n,ast.Assign) and ast.unparse(n.targets[0])=='FILES']
    assert set(files)==set(reviewed['replaced']+reviewed['added']) and len(files)==14
    assert len(baseline)==330 and len(new)==337 and baseline.keys()<=new.keys()
    assert {k for k in new if new[k]!=baseline.get(k)}==set(files)
    assert {k for k in new if k not in baseline}==set(reviewed['added'])
    assert not any(k.startswith(('live/','runtime/','agents/')) for k in files)
    assert len([k for k in files if k.startswith('tests/')])==6
    assert len([k for k in files if k.startswith('dashboard/')])==2
    assert len([k for k in files if k.startswith(('core/','data/'))])==6
    switch=ast.parse(read('switch4.py'))
    assert any(isinstance(n,ast.ImportFrom) and n.module=='deploy_files3' for n in switch.body)
    install,=[n for n in switch.body if isinstance(n,ast.FunctionDef) and n.name=='install']
    guard,=[n for n in ast.walk(install) if isinstance(n,ast.Try)]
    assert [ast.unparse(x) for x in guard.body]==['verify_copy()', 'apply(confirm)']
    assert [ast.unparse(x) for x in guard.handlers[0].body]==['verify(SRC, old)',
        "check(not (HERE / 'installed.json').exists(), 'ambiguous update receipt')",'preserved()', 'fault = exc']
    return list(files)

def tested(files,data):
    t,r,f,h=data
    assert t['manifest']==r['manifest']==h['verified']==PINS['trial02.json']
    assert t['runner']=='396ead7ba7abce730415a70b57e87f6ede88b23881480073d66b2df3bd706299'
    assert t['checks']['tests']==r['tests']==2216 and t['trial']==2
    assert all(t['checks'][k]==0 for k in ['failed','denied','errors','skipped','exit','expected_failures'])
    assert r['verified_sources']==337 and r['changed']==files
    assert all(r[k] is True for k in ['disarmed','stopped_between_scans','unchanged_account_while_copying'])
    assert r['prior_warning_count']==h['warnings']==104
    assert r['before_cycle']+1==h['first_observed_cycle']==f['cycle']==h['cycle']==17738
    assert r['at']<f['published']<=f['at']<=h['at'] and h['watch_only'] is True
    assert f['approved']==0 and f['vetoed']==f['skipped']==f['counts']['candidates']==3
    assert f['vote_counts']==h['ballots']==[12,12,12]
    assert f['counts']['requested']==f['counts']['complete']==0

def verify():
    read('Protocol.md')
    files=authority()
    data=[json.loads(read(n)) for n in ('tests02.json','installed.json','First.json','ready.json')]
    tested(files,data)
    rejected=[]
    for i,key,value in ((1,'changed',files+['unexpected.txt']),(1,'changed',files[:-1]),
        (1,'manifest','mismatch'),(1,'unchanged_account_while_copying',False),(2,'approved',1),
        (2,'cycle',17739),(3,'watch_only',False),(0,'runner','other')):
        bad=deepcopy(data)
        bad[i][key]=value
        try:tested(files,bad)
        except AssertionError:rejected.append(key)
        else:raise AssertionError('mutated receipt accepted')
    return dict(changed_paths=14,unchanged_paths=323,verified_sources=337,offline_tests=2216,
                first_cycle=17738,approved=0,unchanged_warnings=104,watch_only=True,
                receipt_mutations_rejected=len(rejected),denominator='one first scan')
if __name__=='__main__':
    print(json.dumps(verify(),sort_keys=True))
