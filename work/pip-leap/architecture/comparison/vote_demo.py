"""Layout fixture only. Never change a research result or open observations."""
from vote_build import *
from test_compare import asset
def scene():
    ledger=[];trace=[];clean=[];reads=[]
    for i in range(60):
        t=at(i)
        roster=[dict(key=k,rows=[],count=0,rounds=1,faults=0)for k in TEAMS]
        def packet(leader,later):
            read=t+1010 if later else t-6
            if i in (6,7,36) and later or not later and i==28:return {'state':'missing'}
            groups=[]
            for j,k in enumerate(TEAMS):
                rows=[]
                for l,score in enumerate([10,9,11,12,7,9,10,9,5]):
                    if later and i%8==2 and l in (0,3) or later and i%7==3 and l in (1,2,7):continue
                    if l==1 and i%5==1 or score>9 and i==12:continue
                    base='TEST'+str(j)+chr(65+l)+str(i%16)
                    if j==0 and l==0:base='EXAMPLE'
                    if j==2 and l==4:base='AA'*15
                    q='USDT'if (i%5!=1 or score!=9)else'USDC'
                    price=100 if not later else 100+(((j*3+l*19+i)%17)-8)*.63
                    r=asset(base,score,200000-2200*l,q,read-5,price+0.1,price)
                    r.update(team=k,min_order=[.3,None,.82,5][j%4])
                    rows.append(r)
                groups.append(dict(key=k,rows=rows,count=len(rows),rounds=1,faults=int(i==14 and j==1)))
            return dict(state='ready',received=read,packet={'as_of':read-1,'teams':groups,'cycle':1})
        before=packet(0,False);later=packet(0,True)
        for phase,row in zip(TYPES,(before,later)):reads.append(dict(slot=i,phase=phase,status=row['state'],cutoff=stamp(t)))
        x,y,z=run_slot(i,before,later)
        ledger.extend(x);trace.extend(y);clean.extend(z)
    extra,_=explain.summarize(ledger,clean)
    for rec in trace:
        for field in ('entry_exclusions','later_exclusions'):rec[field]=uns(rec[field])
    cases=[assess(k,ledger,60)for k in ARM_KEYS]
    info=dict(compared=cases,slots=60,observations=120,received=sum(r['status']=='ready'for r in reads))
    observed=[]
    for r in clean:
        mask=''.join('1'if k in r['roles'].split()else'0' for k in ROLES)
        observed.append([r['symbol'],r['slot'],r['yes'],mask,r['ask'],r['later_bid'],r['minimum'],r['quote'],r['stamp'],r['later_at'],r['team']])
    return dict(test=True,day='Example only',results=info,rows=ledger,extra=extra,trace=trace,reads=reads,observed=observed,links=[])
if __name__=='__main__':
    confirm()
    data=scene()
    p=BASE/'previewsample';p.mkdir(exist_ok=True)
    assert p.resolve()==p
    (p/'Vote.html').write_bytes(html(data))
    print(len(data['rows']),len(data['observed']),len(html(data)))
