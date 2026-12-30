"""Collect previously repeated subtotals under one source per question. Do not change a study."""
from pathlib import Path
from collections import defaultdict, Counter
from decimal import Decimal as D
from urllib.parse import quote
import csv, hashlib, io, json, sys
HERE=Path(__file__).resolve().parent
AREA=HERE.parent
def build():
    pins={}
    def read(f):
        data=(AREA/f).read_bytes()
        pins[f]=hashlib.sha256(data).hexdigest()
        return data.decode('utf8')
    def get(f):
        return json.loads(read(f))
    def rows(f):
        return list(csv.DictReader(io.StringIO(read(f))))
    inv=get('operator/Inventory.json')
    comp=get('operator/Comparison.json')
    notes=get('operator/PairReview.json')
    meanings=get('operator/Questions.json')
    owners={v['owner']:v for v in inv['owners']}
    assert len(owners)==len(meanings)==len(set(meanings.values()))==128
    assert set(meanings)==set(owners)
    assert not comp['conflicts'] and comp['pairs']==8128 and comp['within_teams']==693 and comp['between_teams']==7435
    assert {(x,y) for x,y,n in notes}=={tuple(r[:2]) for r in comp['flags']} and len(notes)==len(comp['flags'])==21
    assert all(n.strip() for a,b,n in notes)
    out=['# What each assignment decides','','Every row links to its designated proof. The questions describe the boundaries I found on review. They do not create new experiments. [Original assignments](Teams.md) · [Shared inputs](Reuse.md) · [Independent check](../evidence50/critic/Ownership.md)','','## The 21 closest assignment descriptions','','The same words can mean different things. The second review also looked for matching calculations that the wording missed. The [pair table](Pairs.csv) contains every comparison.','','| Assignments | What separates them |','|---|---|']
    def link(x):
        return '['+x+'](../'+quote(owners[x]['file'])+')'
    for a,b,n in notes:out.append('| '+link(a)+' and '+link(b)+' | '+n+' |')
    for team in inv['teams']:
        out+=['','## '+('Evidence' if team['lead']=='evidence50' else team['lead'].title()),'','| Proof by owner | Decision or error covered |','|---|---|']
        for key,r in owners.items():
            if r['team']==team['id']:out.append('| '+link(key)+' | '+meanings[key]+' |')
    # Only the archived scopes named below may reuse these calculations.
    original=get('opportunity/sample/Result.json')
    rest=get('visual/restarts/Restarts.json')['rows']
    assert len(rest)==12 and len(original['counts'])==6
    expanded={(v['hours'],v['feed'],m):(v['full'],v['restart'],v['repeated']) for v in original['counts'] for m in original['each_row_applies_separately_to_micro']}
    assert expanded=={(v['hours'],v['feed'],v['micro']):(v['full_sales'],v['sales'],v['repeated']) for v in rest}
    scope=get('operator/Joint.json')['duplicate_restart_rows']
    assert all(r==n for _,r,n in expanded.values())
    assert {str(h):sum(x[2] for k,x in expanded.items() if k[0]==h) for h in (24,48,72)}==scope=={'24':96,'48':78,'72':60}
    shared=[dict(hours=h,feed=f,extra_per_side_micro_usd=m,full=a,restart=b,also_full=c) for (h,f,m),(a,b,c) in sorted(expanded.items())]
    # Attribute the 24-hour control once. Keep all 48-hour and 72-hour rows with the comparison lead.
    def key(r):return tuple(r[k] for k in ('window','feed','micro'))
    lead={key(r):r for r in rows('ideas/Comparisons.csv') if r['fixed_hours']=='24'}
    residual={key(r):r for r in rows('ideas/residual/Attribution.csv')}
    assert lead.keys()==residual.keys() and len(lead)==8
    mapping=dict(shared='shared',lost='lost',added='added',shared_net_change='shared_delta',lost_net_effect='lost_delta',added_net_effect='added_delta',delta='total_delta')
    attr=[]
    for k,r in sorted(residual.items()):
        assert all(D(r[v])==D(lead[k][x]) for x,v in mapping.items())
        attr.append({z:r[z] for z in ('window','feed','micro',*mapping.values())})
    # Raw nominations, before cash, lot size, stop or occupancy. Preserve empty decisions on the source calendar.
    grid=defaultdict(set); times=Counter()
    for v in rows('challenge/Schedule.csv'):
        k=v['window'],v['feed']
        times[k]+=1
        for typ in ['current','symbol']:
            if v[typ]:grid[k+(typ,)].add((v['decision'],v[typ]))
    assert len(times)==4 and all(n==(1948 if k[0]=='full' else 488) for k,n in times.items())
    tab=read('challenge/lookup/Check.md').replace(',','')
    tab2=read('challenge/overlap/Check.md').replace(',','')
    tab3=read('challenge/independence/Check.md').replace(',','')
    timeset=[]
    for w in ['full','restart']:
        for f in ['kucoin','binance','both']:
            if f=='both':a,b=(grid[w,x,'symbol'] for x in ('kucoin','binance'))
            else:a,b=(grid[w,f,x] for x in ('current','symbol'))
            n,d=len(a&b),len(a|b)
            assert f'{n}/{d}' in tab
            assert (f'| {n} | {d} |' in tab3 if f=='both' else f'{n} / {d}' in tab2)
            timeset.append(dict(window=w,feed=f,comparison='across delayed feeds' if f=='both' else 'current vs delayed',shared=n,union=d))
    assert len(timeset)==6
    # Pin the frozen labels and input bodies too. The record supplies no prices or permission.
    for file in ['opportunity/Scope.md','ideas/Plan.md','ideas/Freeze.json','challenge/Plan.md','challenge/Freeze.json','challenge/independence/Check.md','evidence50/critic/Ownership.md']:
        read(file)
    cache=dict(inputs_sha256=pins,base='work/pip-lab-v1/relay128',fresh_sales=0,
           fixed_sales={'source':'opportunity/sample','only':'PIP-433 fixed 24/48/72 hour sales','rows':shared},
           hold_changes={'source':'ideas/residual','only':'PIP-440 vs fixed 24 hours. Counts and net effects in USD.','rows':attr},
           nominations={'source':'challenge/overlap and challenge/independence','only':'PIP-446 raw schedules, full windows including first-week blanks, exact UTC time and ticker','rows':timeset})
    return {'Boundaries.md':'\n'.join(out)+'\n','Shared.json':json.dumps(cache,indent=2,sort_keys=True)+'\n'}
if __name__=='__main__':
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12) and __debug__
    deliver=build()
    if sys.argv[1:]==['write']:
        assert all(not (HERE/p).exists() for p in deliver)
        for p,s in deliver.items():
            with (HERE/p).open('xb') as f:f.write(s.encode('utf8'))
    else:assert not sys.argv[1:]
    for p,s in deliver.items():assert (HERE/p).read_bytes()==s.encode('utf8')
    print('128 distinct questions mapped to 128 proofs. All 21 flags explained. Shared inputs matched 12 count sets, 56 values and 6 ratios.')
