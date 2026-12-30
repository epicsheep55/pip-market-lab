"""Reconstruct a separately solvent cost stress on previously selected token entries."""
import math,sys
import sibling as s,rotate as r,native as n
from native import ok,read,write,S,U,L
from collections import Counter
def entries(base):
    choices=[(v['buy'],v['ticker'],v['principal'],v)for v in base['trades']]
    if base['incomplete']:
        p=base['incomplete'];choices.append((p['entry'],p['ticker'],p['amount'],None))
    return choices
def wallet(q,base,lo,hi,mode,haircut):
    ok(haircut in (0,1),'unexpected sensitivity')
    m=r.COST[mode];sol=q['SOL']
    price0=sol[lo][0]if m.historical else r.SOL0
    initial=cash=math.floor((8-.01*price0)*U+1e-7);gas=10000000
    complete=True;last=lo-1;blocked=Counter();held=set();changed=0;closed=[];pending=None
    for buy,k,prior,old in entries(base):
        ok(lo<=buy-S<buy<=hi and buy in q[k],'opening')
        if buy-S<=last:
            blocked['overlap']+=1;continue
        rate=sol[buy][0]if m.historical else r.SOL0
        order,why=r.terms(cash,gas,k,held,bool(held)and m.bridge,rate,m)
        if not order:
            blocked[why]+=1;continue
        u,rent,basis=order
        cap=min(.82,(cash/U+gas*rate/L)/10)
        ok(u<=cash and u>=420000 and basis<=cap+1e-9 and cap+1e-9>=.42+.00505*rate
           and gas-rent-m.fee>=1150000,'outside fresh account')
        changed+=int(u!=prior)
        record=r.journey(q[k],sol,k,buy-S,order,m)
        if not record:
            pending=dict(buy=buy,k=k);complete=False;break
        qty,legs=record
        last=legs[-1]['t']
        ok(buy<last<=hi and sum(v['raw']for v in legs)==qty,'exit')
        back=sum(v['out']*(100-haircut)//100 for v in legs)
        fee=m.fee*rate/L+sum(v['fee']for v in legs)
        deposit=rent*rate/L
        n0=(back-u)/U-fee-deposit
        gas-=rent+m.fee*(len(legs)+1);cash+=back-u
        held.add(k)
        ok(gas>=1000000 and cash>=0,'solvent')
        if not haircut:
            ok(old and old['raw']==qty and old['legs']==legs and old['return_raw']==back and old['principal']==u
               and old['gas']==gas and old['cash']==cash and abs(n0-old['net'])<1e-9,'cannot replicate')
        closed.append(dict(buy=buy,sell=last,k=k,u=u,back=back,cost=fee,rent=deposit,gas=gas,cash=cash,net=n0))
    if not haircut:
        ok(not blocked and changed==0 and len(closed)==len(base['trades'])
           and complete==(base['incomplete']is None),'reference changed')
    total=sum(v['net']for v in closed)
    ok(abs(total-((cash-initial)/U-sum(y['cost']+y['rent']for y in closed)))<1e-9,'ledger')
    if complete and not haircut:ok(abs(base['net']-total)<1e-9,'reconcile primary')
    return dict(n=len(closed),net=total if complete else None,pending=pending,cash=cash,gas=gas,closed=closed,
       missed=dict(blocked),resized=changed,original=len(entries(base)))
def book(p,quote,q):
    primary=read('rotation-'+p+'.json')if quote=='USDC'else read('sibling-results.json')['periods'][p]
    modes=tuple(r.COST)if quote=='USDC'else s.MODES
    result=[]
    for a in primary['table']:
        row={}
        for m in modes:
            v=a[m]
            wallet(q,v,*n.bounds(p),m,0)
            row[m]=wallet(q,v,*n.bounds(p),m,1)
        result.append(row)
    return result
def run():
    s.validate()
    names=['Reserve.md','stress_cash.py','sibling-results.json','sibling.py','rotate.py','sibling-lock.json']
    before=n.hashes(names)
    sets={'USDC':{},'USDT':{}}
    for p in s.PERIODS:
        q,_=r.load(p)
        sets['USDC'][p]=book(p,'USDC',q)
        del q
    q=s.data()
    for p in s.PERIODS:sets['USDT'][p]=book(p,'USDT',q)
    for pair,d in sets.items():
        for p,rows in d.items():
            print(pair,p,[round(a['primary']['net'],5)if a['primary']['net']is not None else None for a in rows],flush=True)
    ok(before==n.hashes(names),'input change')
    print(write('reserve-replay.json',dict(audit=sets,sources=before)))
if __name__=='__main__':run()

