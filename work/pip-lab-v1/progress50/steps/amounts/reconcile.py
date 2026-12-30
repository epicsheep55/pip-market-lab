"""PIP-414. Compare two sealed, independent computations using anonymous data only."""
from pathlib import Path
from decimal import Decimal as D
from hashlib import sha256
from datetime import datetime, timezone
import sys,json,runpy
F=Path(__file__).resolve().parent
B=F.parents[1]/'evidence/round56'
def blob(p):
    assert p.resolve()==p and p.is_file()and 0<p.stat().st_size<4_000_000 and p.parent in (F,B)
    return p.read_bytes()
def h(p):return sha256(blob(p)).hexdigest()
def enc(o):return (json.dumps(o,allow_nan=False,indent=2,sort_keys=True)+'\n').encode()
def sources():
    seal=F/'Seal.json'
    assert h(seal)=='d1e14d606f6ea01b4eefd6f264a82190aa0acbcbf2ec435a64bdfda7d6c46c04'
    d=json.loads(blob(seal))
    assert datetime.fromisoformat(d['frozen'])<datetime(2026,12,30,1,tzinfo=timezone.utc)
    for n,f in [('observer',F/'capture.py'),('checks',F/'check_fiction.py'),('plan',F/'Plan.md'),
                ('reader',B/'second.py'),('fixture',B/'check.py'),('freeze',B/'Freeze.md')]:
        assert h(f)==d[n]
    return runpy.run_path(str(F/'capture.py')),runpy.run_path(str(B/'second.py'))
def agree(rows,a,b):
    assert not a['orders'] and not a['automatic_credit']
    for v in [a,b]:assert v['verified_trades']==0 and v['live_authority']is False
    assert b['official_credit']==0 and b['coverage']['ok'] and a['coverage']['ok']
    deltas=[abs(a['coverage'][k]-b['coverage'][k]) for k in ('start_gap_s','end_gap_s','max_gap_s')]
    assert max(deltas)<=.0000005
    for left,right in [('qualifiers','qualified'),('first','first'),('first50','first_50'),('first_usable','first_usable')]:
        assert enc(a[left])==enc(b[right])
    selected=b['qualified']
    assert b['first']==(selected[0]if selected else None)
    for k in ('all','exact50'):
        c=a[k];x=b[k]
        for t,u in [('rows','rows'),('markets','markets'),('verified','market'),('usable','quote'),
                    ('both_risk','risk'),('approved','approved'),('quote_reasons','reasons'),('preliminary','preliminary')]:
            assert enc(c[t])==enc(x[u])
        assert x['risk']+x['veto']==x['rows']==sum(x['reasons'].values())
        assert sum(x['preliminary_reasons'].values())==x['preliminary']
        assert x['approved']<=min(x['risk'],x['preliminary'])
    convert={'verified':'market','usable':'quote','both_risk':'risk'}
    convert_key=lambda k:convert.get(k,k)
    assert [convert_key(k)for k in run_fields()]==b['fields']
    assert b['comparison']['missing']==a['missing']
    assert len(b['pairs'])==len(a['pairs'])==a['exact50']['markets']
    paired=[]
    def key(i):return rows[i]['asset'],rows[i]['pool']
    for first,other in zip(a['pairs'],b['pairs'],strict=True):
        i=first['first'];j=first['second']
        assert other['first']==i and other['next']==j and first['kind']==other['kind']
        assert key(i)==(other['asset'],other['pool'])
        assert rows[i]['principal']==500000
        same=[y['i']for y in rows if (y['asset'],y['pool'])==key(i)]
        exact=[m for m in same if rows[m]['principal']==500000]
        assert [i]+([]if j is None else [j])==exact[:2]
        paired.extend(exact[:2])
        middle=[dict(i=t,principal=rows[t]['principal'])for t in same if t>i and (j is None or t<j)]
        if j is None:
            assert first['kind']=='missing' and other['trailing_without_return']==middle and not other['intervening']
            continue
        assert key(i)==key(j) and not other['trailing_without_return']
        assert other['intervening']==middle and first['between']==[z['i']for z in middle]
        assert first['kind']==('switch' if middle else 'direct')
        assert D(first['elapsed'])==D(other['elapsed_s'])
        assert [convert_key(k)for k in first['changed']]==other['fields_changed']
        assert first['clock_only']==other['time_only']
        for step in ('before','after'):
            assert all(other[step][convert_key(k)]is v for k,v in first[step].items())
    assert len(set(paired))==len(paired)
    assert b['comparison']['later_target_reviews_not_paired']==a['exact50']['rows']-len(paired)
    for name in ('switch','direct'):
        left=a['types'][name];right=b['returns'][name]
        assert left['markets']==b['comparison'][name]
        for t,k in [('markets','markets'),('changes','changed'),('identical','unchanged'),('time_only','time_only'),
                    ('intermediate','intervening_visits')]:assert left[t]==right[k]
        for k,v in left['transitions'].items():
            q=right['transitions'][convert_key(k)]
            assert q['gained']==v['up']and q['lost']==v['down']
            assert q['before']+q['gained']==q['after']+q['lost']==q['any_pass']
            assert q['neither']+q['any_pass']==left['markets']
    assert b['comparison']['unresolved']==(not a['switched_observed']or not a['types']['direct']['markets'])
    return dict(count=len(rows),all=b['all'],exact50=b['exact50'],first=b['first'],first50=b['first_50'],
        first_usable=b['first_usable'],eligible_rows=selected,verified_trades=0,orders=0,automatic_credit=False,
        manual_market_review_needed=bool(selected),live_authority=False,maximum_clock_difference=max(deltas),
        coverage=a['coverage'],comparison=b['comparison'],returns=b['returns'])
def run_fields():
    return 'verified migration rug macro veto quote quote_reason impact_kind band side route_also exit_skipped amount fee back'.split()
def check():
    a,b=sources()
    assert not(F/'Missing.json').exists()
    raw=blob(F/'Rows.json')
    rows=b['decode'](raw)
    independent=b['calculate'](rows)
    assert blob(B/'Result.json')==b['canonical'](independent)
    primary=a['verify']()
    return dict(agree=True,study=agree(rows,primary,independent),observer=h(F/'capture.py'),
        attempt=h(F/'Attempt.json'),projection=h(F/'Rows.json'),result=h(F/'Study.json'),second=h(B/'Result.json'),
        seal=h(F/'Seal.json'),review=h(F/'reconcile.py'))
def fictional():
    a,b=sources()
    demo=runpy.run_path(str(F/'check_fiction.py'))
    rows=demo['study']()
    i=0
    def run(sample):
        other=b['calculate'](b['decode'](enc(sample)))
        return agree(sample,demo['judge'](sample),other)
    for mode in ('switch','direct','neither','all_target','other','late','preliminary','missing','empty_proof'):
        x=[r.copy()for r in rows]
        for r in x:
            if mode in ('direct','all_target','other'):
                r['principal']=750000 if mode=='other' or (mode=='direct' and r['asset']!=3)else 500000
                r['threshold']=(19*r['principal']+19)//20+2*r['fee']
            if mode=='neither'and r['i']>2:
                r['principal']=750000;r['threshold']=712500+2*r['fee']
            if mode=='late'and r['i']%3==0:r['migration_at']=r['at']-91
            if mode=='preliminary'and r['i']==8:r['rug']=True
            if mode=='empty_proof':
                r['migration_at']=None;r['confirmed']=False;r['covered']=False
            if mode=='missing' and r['i']==8:
                r['principal']=750000;r['threshold']=772500
        checked=run(x)
        assert checked['count']==30
        i+=1
    print('Agreed on',i,'fictional sets')
if __name__=='__main__':
    assert __debug__ and sys.flags.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)
    if sys.argv[1:]==['demo']:fictional()
    elif sys.argv[1:] in (['record'],['verify']):
        outcome=check()
        dest=F/'Agreement.json'
        if sys.argv[1]=='record':
            assert dest.resolve()==dest
            with dest.open('xb')as fp:fp.write(enc(outcome))
        assert blob(dest)==enc(outcome)
        print(h(dest),outcome['study']['count'],outcome['study']['comparison'])
    else:raise SystemExit('unknown command')
