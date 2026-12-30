"""Point-in-time price follow-up of recorded wallet-sized votes. No external requests."""
from __future__ import annotations
from decimal import Decimal as D
from collections import Counter,defaultdict
import time,sys
import wallet_votes as w
import native as n
from native import H,S,U,ok,ROOT,read
p=w.p
OPEN=n.stamp('2026-12-25T21:35')
END=n.stamp('2026-12-26T12:00')
CLOSE=n.stamp('2026-12-26T13:05')
LOCK='follow-prices-lock.json'
FILES=['NearVotes.md','follow_prices.py','test_follow_prices.py','wallet_votes.py','alignment.py','replay.py']
def freeze():
    ok(time.time()<OPEN and not (ROOT/LOCK).exists(),'already started')
    print(n.write(LOCK,dict(sealed=time.time(),hashes=n.hashes(FILES))))
def verify():
    lock=read(LOCK)
    ok(lock['sealed']<OPEN and lock['hashes']==n.hashes(FILES),'method changed')
def cost(amount,returned,rent,bridge):
    ok(type(amount)is int and 420000<=amount<=820000 and type(returned)is int and 0<returned<2**64
       and type(bridge)is bool and rent in (767350,754475),'quote inputs')
    rate=D('61.29')/10**9
    f=50000*rate
    u=amount/D(U)
    s=returned/D(U)
    deposits=(rent+bridge*754475)*rate
    debit=u+(rent+754475)*rate+f
    def safe(x):
        return min(s,D('.97')*u)-f>D('.85')*(u+f+x)
    return dict(kept=debit<=D('.8'),initial=debit<=D('.82'),room=safe(deposits),prior_room=safe(0),
           hurdle=float((u+deposits+2*f)/s-1),prior_hurdle=float((u+2*f)/s-1))
def category(x):
    if x['watch']or not x['market']or not x['good']or not OPEN<=x['t']<END:return None
    k=len(x['y'])
    if k<8:return None
    if not x['guards']:return 'veto'
    if not x['clean']:return 'no_price'
    if x['approved']:
        ok(k>=10 and x['required'],'invalid approval')
        return 'full'
    return 'near'if k<10 else'other'
def inspect(r,x):
    ok(w.reduce_one(r)==x and category(x)in ('near','full'),'wrong reference')
    c=p.evidence(r);rent={p.TOKEN_PROGRAM:754475,p.TOKEN_2022:767350}.get(c.token_program)
    ok(c.quote_mint in (p.WSOL,p.USDC)and p.pool_key(c),'unknown market')
    return dict(cycle=x['cycle'],tag=x['tag'],pool=p.pool_key(c),hash=x['hash'],price=c.price,t=x['t'],cohort=category(x),
        cost=cost(c.entry_quote_raw,c.return_quote_raw,rent,c.quote_mint==p.WSOL))
def follow(signal,tape,minutes,through):
    begin=signal['t']+minutes*60
    deadline=min(begin+S+90,CLOSE)
    seen=None
    for r in tape:
        if (r['good']and r['token']==signal['tag']and r['pool']==signal['pool']
            and begin<=r['obs']<=begin+S and r['obs']<=r['t']<=min(deadline,through)):
            seen=r;break
    if not seen:return 'missing' if deadline<=through else 'waiting'
    ok(seen['p']>0 and signal['price']>0,'bad price')
    return seen['p']/signal['price']-1
def tally(rows,index,through):
    first={}
    for r in rows:first.setdefault(r['tag'],r)
    sample=list(first.values())
    out=dict(reviews=len(rows),tokens=len(sample))
    out.update({k:sum(r['cost'][k]for r in sample)for k in ['kept','initial','room','prior_room']})
    out['ready']=sum(r['cost']['kept']and r['cost']['room']for r in sample)
    for mins in (15,60):
        counts=Counter()
        for r in sample:
            change=follow(r,index[r['pool']],mins,through)
            if type(change)is str:counts[change]+=1;continue
            counts['priced']+=1
            c=r['cost']
            counts['positive']+=change>0
            counts['above']+=change>c['hurdle']
            counts['existing']+=change>c['prior_hurdle']
            counts['eligible']+=change>c['hurdle']and c['kept']and c['room']
        ok(sum(counts[k]for k in ('priced','waiting','missing'))==len(sample)
           and counts['eligible']<=counts['above']<=counts['existing']<=counts['priced'],'follow-up counters')
        out[str(mins)]={k:counts[k]for k in ('priced','waiting','missing','positive','above','existing','eligible')}
    return out
def plan(j):
    verify()
    pkt,bases=w.inputs(j)
    w.report(j)
    live=read(f'wallet-votes-{j}.json')['rows']
    keep=[x for x in live if category(x)]
    samples=[x for x in keep if category(x)in ('near','full')]
    return pkt,Counter(category(x)for x in keep),samples
def dependencies(j):return n.hashes([LOCK,f'wallet-votes-{j}.json',f'replay-{j}.json'])
def report(j):
    if j==1:return None
    pkt,counts,samples=plan(j)
    v=read(f'follow-prices-{j}.json')
    ok(v['dependencies']==dependencies(j) and len(v['rows'])==len(samples),'evidence mismatch')
    for a,b in zip(v['rows'],samples):
        ok((a['tag'],a['cycle'],a['hash'],a['t'],a['cohort'])==(b['tag'],b['cycle'],b['hash'],b['t'],category(b)),'wrong decision')
    out={k:counts[k]for k in ('veto','no_price','other')}
    index=defaultdict(list)
    for r in pkt['rows']:
        index[r['pool']].append(r)
    for k in ('near','full'):
        sel=[a for a in v['rows']if a['cohort']==k]
        out[k]=tally(sel,index,pkt['through'])
        ok(out[k]['reviews']==counts[k],'wrong totals')
    return dict(**out,through=n.iso(pkt['through']))
def capture(j):
    pkt,counts,samples=plan(j)
    old=[]
    if j>2:
        report(j-1);old=read(f'follow-prices-{j-1}.json')['rows']
    left=samples[len(old):]
    if left:
        lookup={(r['cycle'],r['hash']):r for r in left}
        rows=list(reversed(list(p.journal(p.STATE,left[0]['t']))))
        for r in rows:
            x=lookup.get((r['cycle'],r['evidence_hash']))
            if x is not None:old.append(inspect(r,x))
    ok(len(old)==len(samples),'history rolled')
    print(n.write(f'follow-prices-{j}.json',dict(dependencies=dependencies(j),rows=old)))
    print(report(j))
if __name__=='__main__':
    if sys.argv[1]=='seal':freeze()
    else:capture(int(sys.argv[1]))

