"""After-the-fact sensitivity, using the same targets and clocks. Never infer a fill."""
from decimal import Decimal as D, ROUND_CEILING
from collections import defaultdict
import sys
import follow_prices as f
import native as n
from native import ok,read
p=f.p
KEYS=('existing','full_return','adverse','retained')
def thresholds(principal,raw,rent,bridge):
    reference=f.cost(principal,raw,rent,bridge)
    rate=D('61.29')/1000
    extra=(rent+int(bridge)*754475)*rate
    fee=50000*rate
    def level(legs,held,den=100):
        total=D(principal)+legs*fee+held
        want=(total*100/den).to_integral_value(rounding=ROUND_CEILING)
        return float(want/raw-1)
    k=3+int(bridge)
    z=dict(existing=level(2,0),full_return=level(k,0),adverse=level(k,0,99),retained=level(2,extra))
    ok(abs(z['existing']-reference['prior_hurdle'])<1/raw+1e-12 and abs(z['retained']-reference['hurdle'])<1/raw+1e-12
       and z['existing']<=z['full_return']<=z['adverse']<=z['retained'],'cost reconciliation')
    return z
def originals(j):
    f.report(j)
    file=f'follow-prices-{j}.json'
    selected={}
    for v in read(file)['rows']:
        if v['cohort']=='full':selected.setdefault(v['tag'],v)
    return list(selected.values()),n.hashes([file,'storage_case.py','StorageSensitivity.md'])
def fetch(j):
    samples,files=originals(j)
    records=[]
    if j>2:
        report(j-1)
        records=read(f'storage-case-{j-1}.json')['records']
    rest=samples[len(records):]
    if rest:
        lookup={(s['cycle'],s['hash']):s for s in rest}
        for r in reversed(list(p.journal(p.STATE,rest[0]['t']))):
            v=lookup.get((r['cycle'],r['evidence_hash']))
            if not v:continue
            c=p.evidence(r)
            ok(f.inspect(r,f.w.reduce_one(r))==v,'observation mismatch')
            rent={p.TOKEN_PROGRAM:754475,p.TOKEN_2022:767350}[c.token_program]
            raw=[c.entry_quote_raw,c.return_quote_raw,rent,c.quote_mint==p.WSOL]
            ok(f.cost(*raw)==v['cost'],'costs changed')
            records.append(dict(digest=v['hash'],raw=raw))
    ok(len(records)==len(samples),'incomplete')
    print(n.write(f'storage-case-{j}.json',dict(deps=files,records=records)))
    print(report(j)['totals'])
def report(j):
    if j==1:return None
    selected,files=originals(j)
    doc=read(f'storage-case-{j}.json')
    ok(len(selected)==len(doc['records'])and files==doc['deps'],'source')
    z=read(f'replay-{j}.json')
    idx=defaultdict(list)
    for r in z['rows']:idx[r['pool']].append(r)
    totals={k:0 for k in (*KEYS,'priced','waiting','missing')}
    data=[]
    for s,v in zip(selected,doc['records']):
        ok(s['hash']==v['digest'] and f.cost(*v['raw'])==s['cost'],'changed quote')
        limits=thresholds(*v['raw'])
        change=f.follow(s,idx[s['pool']],60,z['through'])
        status=change if isinstance(change,str)else 'priced'
        totals[status]+=1
        if status=='priced':
            for k in KEYS:totals[k]+=change>limits[k]
        data.append(dict(time=n.iso(s['t']),levels=limits,status=status,move=change if status=='priced'else None))
    return dict(totals=totals,rows=data)
if __name__=='__main__':fetch(int(sys.argv[1]))

