"""A read-only split of published scanner cohorts, without any order records."""
from pathlib import Path
import json,sys,time
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'screen_size'))
import measure as base
day=base.day
check=day.check
PARENT='42977f943f97585b44521957d9d50aa62199b4094cf00d66991483e0151ba828'
CAT=('direct','wrapped','other_pump','other_venue')
def method():
    base.verify(PARENT)
    return dict(parent=PARENT,files={p:day.sha(day.blob(HERE/p))for p in ('Plan.md','split.py','test.py')})
def save(name,obj):
    f=HERE/name
    check(f==f.resolve()and f.parent==HERE)
    raw=day.reader.enc(obj)+b'\n'
    if not f.exists():
        with f.open('xb')as file:file.write(raw)
    check(day.blob(f)==raw)
    return day.sha(raw)
def select(v):
    if v['pool'][3]!='pumpswap':return 'other_venue'
    return v['denomination'] if v['denomination']in CAT[:2]else'other_pump'
def count(reader,items):
    required=reader.MINIMUM
    risk=set(reader.VETOES)
    yes={role:sum(role in v['yes']for v in items)for role in reader.NAMES}
    return dict(reviews=len(items),pools=len({v['pool']for v in items}),clean=sum(v['clean']for v in items),
                bound=sum(v['quote_kind']=='bound'for v in items),migration=yes['MIGRATION'],
                both_risk=sum(risk<=v['yes']for v in items),
                both_flow=sum({'WHALE_TRACKER','VOLUME_ANALYST'}<=v['yes']for v in items),
                ten=sum(len(v['yes'])>=10 for v in items),mandatory=sum(required<=v['yes']for v in items),
                approvals=sum(v['approved']for v in items),best=max([0]+[len(v['yes'])for v in items]),yes=yes)
def reconcile(allrows,groups):
    day.fixed_only(groups)
    check(set(groups)==set(CAT))
    for group in groups.values():
        n=group['reviews']
        check(group['pools']<=n and bool(group['pools'])==bool(n))
        check(group['approvals']<=min(group['ten'],group['mandatory']))
        check(group['mandatory']<=min(group['migration'],group['both_risk']))
        check(group['best']<=12 and (group['best']>=10)==bool(group['ten']))
        check(set(group['yes'])==set(allrows['negative']))
        check(all(0<=x<=n for x in group['yes'].values()))
    for field,target in [('reviews','rows'),('pools','pools'),('clean','history_consistent'),
                          ('approvals','stored_approvals'),('both_risk','both_veto_yes'),('both_flow','smart_and_volume')]:
        check(sum(x[field]for x in groups.values())==allrows[target])
    check(allrows['best']==max(q['best'] for q in groups.values()))
    check(sum(x['ten']for x in groups.values())==sum(allrows['histogram'][10:]))
    for name,n in allrows['negative'].items():
        check(sum(q['yes'][name]for q in groups.values())==allrows['rows']-n)

def take(i,source,pin):
    check(type(i)is int and 0<=i<5)
    cfg=day.confirmed(HERE/'Design.json',pin)
    check(cfg['design']==method())
    parent=day.confirmed(HERE.parent/'visits'/('window-%d.json'%i),source)
    check(parent['pin']==day.ORIGINAL)
    reader=day.gate.visits()
    a,b=reader.INTERVALS[i]
    check(time.time()>b+30)
    parse=reader.parse
    assets=base.constants()
    reader.parse=lambda raw:base.prices.decorate(raw,lambda q:base.lot.item(parse,q),assets)
    rows,bad=reader.source(a,b)
    restored=reader.aggregate(rows,bad.copy(),a,b)
    check(day.reader.enc(restored)==day.reader.enc(parent['summary']),'cannot reproduce exact public denominator')
    visits,_=base.lot.prepare(reader,rows,bad,a,b)
    groups={c:count(reader,[v for seq in visits.values()for v in seq if select(v)==c])for c in CAT}
    reconcile(restored['all'],groups)
    check(cfg['design']==method())
    result=dict(index=i,pin=pin,source=source,groups=groups)
    h=save('Split-%d.json'%i,result)
    print('split',i,h)
    for name,q in groups.items():
        print(name,*[q[f]for f in ('reviews','pools','migration','bound','both_risk','mandatory','ten','approvals','best')])

if __name__=='__main__':
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    if sys.argv[1:]==['seal']:print('sealed',save('Design.json',dict(design=method())))
    else:take(int(sys.argv[1]),sys.argv[2],sys.argv[3])
