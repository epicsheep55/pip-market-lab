"""One offline assessment of the second-stage candidate replacement rule."""
from pathlib import Path
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parent))
from reserve_checked import *
from novelty import reserve
def score(c,backwards):
    given=parameters(c)
    if backwards:
        given['quotes']=tuple(reversed(given['quotes']))
        for k in ('catalog','providers','last'):
            if type(given[k]) is dict:given[k]=dict(reversed(given[k].items()))
    before={k:v.copy()if type(v)in (list,dict)else v for k,v in given.items()}
    try:answer=reserve(**given)
    except ValueError:answer='ValueError'
    assert given==before
    return answer
def run(tag):
    assert tag.isalnum()
    sources=pins('ReserveSeal.json','reserve_run.py','../novelty.py')
    assert sources['ReserveSeal.json']=='d3f1785c96cac310e375790ff8fde5b168b42b246667d8a7cffe0a491091550c'
    receipt=json.loads((here/'ReserveSeal.json').read_bytes())
    assert receipt['sources']==pins(*receipt['sources']) and forecast()==receipt['predictions']
    results=[]
    errors=[]
    endings={}
    def compare(label,c,first,expect):
        variants=(False,True)if expect!='ValueError' else (False,)
        entry=dict(label=label,name=c.tag,expected=stamp(binary(expect)),actual=[],
                   status=expect[1] if expect!='ValueError' else 'ValueError')
        for v in variants:
            val=score(c,v)
            entry['actual'].append(stamp(binary(val)))
            if binary(val)!=binary(expect):
                errors.append(dict(label=label,name=c.tag,backwards=v,expect=expect,actual=val))
                continue
            if expect=='ValueError':continue
            out,status=val
            strict(c,out)
            if status=='replaced':
                ids=out['shortlist']
                changes=[i for i,(x,y) in enumerate(zip(ids,first['shortlist'],strict=True)) if x!=y]
                assert changes==[index(first)]
                old,new=first['shortlist'][changes[0]],ids[changes[0]]
                assert old['asset']in c.last and new['asset']not in c.last
                assert (old['group'],old['venue'])==(new['group'],new['venue'])
                assert new['asset']not in {r['asset'] for r in first['shortlist']}
                assert dict(out,shortlist=first['shortlist'])==first
            else:assert out==first
        results.append(entry)
    for c,first in sealed():
        compare('adversarial',c,first,ref(c,first) if first!='ValueError' else 'ValueError')
    for stage,c in extras():
        first=choose(c)
        e=ref(c,first)
        assert stage==e[1]
        compare('new',c,first,e)
    for mode,t,c,first,expect,n in longitudinal():
        compare(mode,c,first,expect)
        endings[mode]=n
    for c,first,expect in team_sets():
        compare('shared',c,first,expect)
    by={
        k:dict(Counter(r['status']for r in results if r['label']==k))
        for k in sorted(set(r['label']for r in results))}
    totals=dict(Counter(r['status']for r in results))
    assert sources==pins(*sources)and receipt['sources']==pins(*receipt['sources'])
    report=dict(sources=sources,results=results,logical=len(results),calls=sum(len(r['actual'])for r in results),
                mismatch=len(errors),errors=errors,by=by,totals=totals,distinct=endings)
    print('Reserve',save(here/f'Reserve-{tag}.json',report),report['logical'],report['calls'],'mismatches',len(errors))
    print(by,totals,endings)
    assert not errors and set(totals)=={'single','fresh','empty','limit','replaced','unavailable','ValueError'}
if __name__=='__main__':
    assert __debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)
    run(sys.argv[1])
