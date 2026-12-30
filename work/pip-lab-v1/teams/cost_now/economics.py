"""PIP-208. Deterministic arithmetic. Local receipts only. No service calls."""
import collections,datetime as dt,hashlib,json,sys
from pathlib import Path
assert sys.version_info[:2]==(3,12) and __debug__
here=Path(__file__).resolve().parent
base=here.parents[1]
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def load(path):
    return json.loads(path.read_text(encoding='utf8'))
def save(name,data):
    path=here/name
    payload=(json.dumps(data,sort_keys=True,indent=2)+'\n').encode()
    if not path.exists() and sys.argv[1:]==['run']:
        with path.open('xb') as f:
            f.write(payload)
    assert path.read_bytes()==payload, name
    return digest(path)
def ceil(a,b):
    return (a+b-1)//b
def gas(f,px):
    # px is USD per SOL in 1e-8, f lamports. Round separately on each transaction.
    return ceil(f*px,10**11)
def buy(p,px,b):
    return p*(10000-b)*10**7//px
def sell(lot,px,b):
    return lot*px*(10000-b)//10**15
def floor75(q):
    return q*9925//10000
def fee_grid():
    grid=[]
    for cents in [6000,6129,10000,15000]:
        for model in ['L5000','L21000','L50000','USD310','USD3100']:
            f=gas(int(model[1:]),cents*10**6) if model[0]=='L' else int(model[3:])
            for b in [0,10,20,50]:
                for n in [2,3]:
                    p=620000
                    cost=n*f
                    prod=p*(10000-b)**2
                    first=ceil((p+cost+1)*10**14,prod)-10**6
                    def net(t):
                        return prod*(10**6+t)//10**14-p-cost
                    assert net(first)>0>=net(first-1)
                    grid.append(dict(sol_cents=cents,model=model,bp=b,billed=n,
                        charge_each=f,total_fee=cost,needed_sale=p+cost+1,
                        first_rise_ppm=first,at_first=net(first),one_below=net(first-1),
                        flat=net(0),up_70bp=net(7000)))
    return grid
def synthetic():
    p=620000
    expected=buy(p,6000000000,10)
    rows=[]
    for label,lot in [('expected',expected),('minimum',floor75(expected))]:
        estimate=sell(lot,6042000000,10)
        low=floor75(estimate)
        for f in (5000,21000,50000):
            costs=gas(f,6000000000)*2
            rows.append(dict(buy=label,lot=lot,sale_expected=estimate,sale_minimum=low,
                lamports=f,network=costs,net_expected=estimate-p-costs,net_minimum=low-p-costs))
    return rows
def deposit():
    d=(128+165)*2575
    assert d==754475
    amt=gas(d,6000000000)
    cases=[]
    for f in [5000,21000,50000]:
        cost=gas(f,6000000000)
        cases.append(dict(lamports=f,one_deposit_lamports=d,deposit_micros_ceil=amt,
            opening_including_deposit=620000+amt+cost,
            first_positive_without_new_deposit_or_returned_inline=620000+2*cost+1,
            first_positive_unreturned=620000+amt+2*cost+1,
            first_positive_returned_extra_paid_close=620000+3*cost+1))
    return cases
def direct():
    items=[]
    for i in range(0,18,2):
        def get(j):
            p=base/f'direct_hour/Part-{j:02}.json'
            if not p.exists():return {}
            row=load(p)
            assert row['index']==j and not row['halt']
            return row['observations']['WSOL']
        a,c=get(i),get(i+1)
        opening=a.get('buy',dict(status='missing'))
        immediate=a.get('immediate',dict(status='missing'))
        later=c.get('later',dict(status='missing'))
        d=dict(index=i,opening=opening['status'],immediate=immediate['status'],
               later=later['status'],paired=False,estimates=None)
        if 'in_qty' in opening:assert opening['in_qty']==620000
        if all(x['status']=='ok' for x in (opening,immediate,later)):
            assert all(x['path']=='direct' and x['minimum']==floor75(x['expected']) for x in (opening,immediate,later))
            assert later['in_qty']==immediate['in_qty']==opening['minimum']
            assert 0<=immediate['got']-opening['got']<=20000 and 3510000<=later['got']-opening['got']<=3690000
            d.update(paired=True,estimates={k:[v['expected'],v['minimum']] for k,v in
                [('buy',opening),('immediate',immediate),('later',later)]})
        items.append(d)
    return dict(blocks=items,opening_counts=dict(collections.Counter(x['opening'] for x in items)),pairs=sum(x['paired'] for x in items))
def limit(fn):
    if fn(0)<=0:return dict(last=None,at_zero=fn(0))
    low,high=0,50001
    while low+1<high:
        m=(low+high)//2
        if fn(m)>0:low=m
        else:high=m
    assert fn(low)>0 and (low==50000 or fn(high)<=0)
    return dict(last=low,at=fn(low),at_next=None if low==50000 else fn(high),capped=low==50000)
def reprice():
    ledger=load(base/'sol_case/Ledger.json')
    prior=load(base/'sol_cost/Cells.json')
    outcomes=load(base/'sol_case/Outcomes.json')['results']
    final=ledger['8000000/full/standard/passive'][0][5]
    assert final==6119000000
    modes={}
    checks=0
    for mode in ('seller','buyer','clock','passive'):
        key='8000000/full/standard/'+mode
        rows=ledger[key]
        o=outcomes[key]
        assert len(rows)==o['sales'] and o['unresolved']==0
        assert o['initial_cash']==6474900 and o['untouched']==7086800
        assert all(earlier[1]<=later[0] for earlier,later in zip(rows,rows[1:]))
        for row in rows:
            t,u,stop,lot,e,x,g,c,h,net=row
            assert t+3600<=u and stop in (0,1)
            assert buy(400000,e,50)==lot and sell(lot,x,50)==g and net==g-400000-gas(21000,e)-gas(21000,x)
        worst=max(max(r[4:6]) for r in rows)
        hist={}
        for b in [0,10,20,50]:
            pre=[sell(buy(400000,r[4],b),r[5],b)-400000 for r in rows]
            def calc(f):
                vals=[v-gas(f,r[4])-gas(f,r[5]) for v,r in zip(pre,rows,strict=True)]
                return [sum(vals),sum(vals)-max(vals)]
            scenarios={}
            for f in (0,5000,21000,50000):
                pair=calc(f)
                if mode!='passive':
                    assert pair==prior[key][str(f)][b]
                    checks+=1
                cash=o['initial_cash']+sum(pre)
                rem=10000000-2*len(rows)*f
                marked=cash+rem*final//10**11
                if b==50 and f==21000:
                    assert [o['event'],o['without_best']]==pair and cash==o['final_cash'] and rem==o['held_lamports'] and marked==o['marked']
                scenarios[str(f)]=dict(event=pair[0],less_best=pair[1],
                    charged_failure_less_best=pair[1]-gas(f,worst),
                    recovered=sum(pre)+len(rows)*400000,purchases=len(rows)*400000,
                    cash=cash,remaining_gas=rem,marked=marked,vs_hold=marked-o['untouched'],vs_cash=marked-8000000)
            bounds={}
            if mode!='passive':
                for idx,label in enumerate(['all','less_best']):
                    for fail in [0,1]:
                        bounds[label+('_plus_failure' if fail else '')]=limit(lambda f:calc(f)[idx]-fail*gas(f,worst))
            hist[str(b)]=dict(scenarios=scenarios,bounds=bounds,fixed3100=sum(pre)-len(rows)*6200,
                fixed3100_less_best=sum(pre)-max(pre)-(len(rows)-1)*6200)
        modes[mode]=dict(n=len(rows),start_utc=dt.datetime.fromtimestamp(rows[0][0]+3600,dt.UTC).isoformat(),
            end_utc=dt.datetime.fromtimestamp(rows[-1][1],dt.UTC).isoformat(),worst_px_e8=worst,bp=hist)
    return dict(modes=modes,matched_active_pairs=checks,untouched=7086800,cash_control=8000000)
def main():
    assert sys.argv[1:] in (['run'],['check'])
    pin=load(here/'Freeze.json')
    for k,h in pin['files'].items():assert (digest(base/k) if (base/k).is_file() else None)==h,k
    assert gas(5000,6000000000)==300 and gas(5000,6000000001)==301
    assert buy(400000,6000000000,50)==6633333 and sell(6633333,6000000000,50)==396009
    assert limit(lambda x:100-x)['last']==99 and limit(lambda x:-x)['last'] is None
    code=save('Code.json',dict(script=digest(Path(__file__).resolve()),freeze=digest(here/'Freeze.json')))
    grid=fee_grid()
    assert len(grid)==160
    report=dict(hurdles=grid,example=synthetic(),setup=deposit(),archived=direct(),historical=reprice())
    receipt=save('Evidence.json',report)
    print('receipt',save('Receipt.json',dict(code=code,evidence=receipt,python='3.12')))
    print('archived',report['archived']['opening_counts'],report['archived']['pairs'])
    print('synthetic',report['example'])
    print('setup',report['setup'])
    for row in grid:
        if row['sol_cents']==6000 and row['billed']==2: print(row['model'],row['bp'],row['first_rise_ppm'],row['up_70bp'])
    for name,r in report['historical']['modes'].items():
        print(name,r['n'],r['start_utc'],r['end_utc'])
        for b,d in r['bp'].items():
            print(b,[(k,q['event'],q['less_best'],q['marked']) for k,q in d['scenarios'].items()],d['fixed3100'],d['bounds'])
if __name__=='__main__':main()
