"""Offline PIP-234 challenge against a frozen, independent result set."""
from pathlib import Path
import sys,dataclasses
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
from preflight import references,save,stamp,binary
from oracle import *
sys.path.insert(1,str(here.parent))
import screen as primary

PIN='a4143261e87684e0b06a91a0610090e7e4ef969eaf53af03e57c282a93b6b538'
def sealed():
    b=(here/'Preflight.json').read_bytes()
    assert stamp(b)==PIN
    import json
    known=json.loads(b)
    meta,fixtures=references()
    assert dict(at=known['at'],**meta)==known
    return fixtures
def strict(c,o):
    assert set(o)=={'counts','rejects','used','shortlist','research_only'} and o['research_only'] is True
    assert all(type(x)is int and x>0 for x in o['rejects'].values())
    assert set(o['used'])==set(c.providers)
    assert all(type(x)is int and x>=0 for x in o['used'].values())
    assert all(type(x)is int and x>=0 for x in o['counts'].values())
    rows=o['shortlist'];cnt=o['counts']
    assert len(rows)==len({r['asset']for r in rows})==cnt['selected']==sum(o['used'].values())<=c.capacity
    assert sum(o['rejects'].values())+len(rows)==cnt['input']==len(c.rows)
    assert cnt['input']>=cnt['fresh']>=cnt['pairs']>=cnt['eligible']>=cnt['assets']>=cnt['waiting']>=cnt['selected']
    for v,(slots,pause,denied) in c.providers.items():
        assert sum(r['venue']==v for r in rows)==o['used'][v]<=(0 if pause>c.now or denied else slots)
    for r in rows:
        assert set(r)=={'venue','pair','asset','group','at'}
        assert 0<=c.now-r['at']<=60
        assert c.catalog[r['venue'],r['pair']][:2]==(r['asset'],r['group'])
        assert r['asset'] not in (c.last or {}) or c.now-c.last[r['asset']]>=300
def parameters(c):
    return dict(quotes=[primary.Quote(*x)for x in c.rows],catalog={k:primary.Market(*v)for k,v in c.catalog.items()},
                providers={k:primary.Budget(*v)for k,v in c.providers.items()},now=c.now,ticket=c.ticket,
                capacity=c.capacity,last=None if c.last is None else dict(c.last),turn=c.turn)
def call(c,order):
    args=parameters(c)
    if order=='reverse':
        args['quotes']=tuple(reversed(args['quotes']))
        for name in ('catalog','providers','last'):
            if type(args[name])is dict:args[name]=dict(reversed(args[name].items()))
    elif order=='mixed':
        Random(738907).shuffle(args['quotes'])
    before={k:v.copy()if type(v)in (list,dict) else v for k,v in args.items()}
    try:result=primary.screen(**args)
    except ValueError:result='ValueError'
    assert args==before
    return result
def pins(*names):
    return {n:stamp((here/n).read_bytes())for n in names}
def audit(tag):
    assert tag.isalnum()
    snapshot=pins('audit.py','Preflight.json','../screen.py')
    source=sealed()
    cases={}
    errors=[]
    for c,expected in source:
        received=[]
        orders=('given','reverse','mixed')if expected!='ValueError'else ('given',)
        for order in orders:
            actual=call(c,order)
            received.append(stamp(binary(actual)))
            if binary(actual)!=binary(expected):
                errors.append(dict(name=c.tag,order=order,expected=expected,actual=actual))
            elif type(actual)is dict:strict(c,actual)
        cases[c.tag]={'expected':stamp(binary(expected)),'actual':received}
    assert pins(*snapshot)==snapshot
    valid=[(c,v)for c,v in source if type(v)is dict]
    body=dict(sources=snapshot,cases=cases,comparisons=sum(len(a['actual'])for a in cases.values()),errors=errors,
              accepted_calls=len(valid),invalid_calls=len(source)-len(valid),total_rows=sum(len(c.rows)for c,v in valid),
              hand_checks=sum(c.expect is not None for c,v in valid),reasons=sorted({x for _,v in valid for x in v['rejects']}))
    print('Receipt',save(here/f'Audit-{tag}.json',body),body['comparisons'],'mismatches',len(errors))
    print('First examples',errors[:2])
    assert not errors
if __name__=='__main__':
    assert __debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)
    audit(sys.argv[1])
