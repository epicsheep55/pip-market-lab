"""Offline audit of four specifically released summaries, without consulting any source captures."""
from pathlib import Path
from hashlib import sha256
import json,csv
from fractions import Fraction as F
FILES={"tick-01.json":"827184ce52d143769f56f0e04abe10087c827cf9c7cd6681ff9c86bf25d77a03",
       "flags-01.csv":"68017b41431972cf586967c7134fbf3c941176a63f7af4f4c5e4e211310c0ab3",
       "public-05.json":"6dec3bf4969940b80a23119260801964bd582dc2609bbc9e3dd4e0f052f738ed",
       "floors-05.json":"1c0473e10111abd1931e49b4b3e01e80793a470b548932163b6afc6251b82a03"}
def get(root):
    out=[]
    for name,h in FILES.items():
        b=(root/name).read_bytes()
        assert sha256(b).hexdigest()==h
        out.append(json.loads(b,parse_float=F) if name.endswith('json') else list(csv.DictReader(b.decode('utf-8-sig').splitlines())))
    return out

from datetime import datetime
from collections import Counter
from closed04 import read,equal,support,mean
HOME=Path(__file__).resolve().parent
ROOT=HOME.parent/'architecture/handoffs'
VOTES='MARKET_RISK LIQUIDITY_DATA TURNOVER ACTIVITY DIRECTION RANGE_POSITION VWAP OVEREXTENSION BEST_BID BEST_ASK CHANGE_5M CHANGE_15M'.split()
def gross(a,b):return 100*(b/a-1)
def net(a,b):return 100*(F(998,1000)*b/a-1)
def near(a,b,t=F(1,10**9)):
    assert (a is None and b is None) or abs(a-b)<=t,(a,b)
def stamp(utc):
    d=datetime.fromisoformat(utc)
    return F(int(d.timestamp()))+F(d.microsecond,1000000)
def timing(t,flags):
    assert t['received']==t['scheduled']==t['slots']==1
    assert t['complete']<=t['rows']
    assert t['by_class']['flags']['total']==len(flags)
    assert t['by_class']['nines']['total']==0
    assert sum(t['by_class']['in_book'+str(x)]['total'] for x in range(3))==len(flags)
    votes={}
    for r in flags:
        bits=[r[v] for v in VOTES]
        assert set(bits)<={'YES','NO'} and bits[:2]==['YES']*2
        n=bits.count('YES')
        assert n==int(r['yes']) and n>=10
        assert all(int(r[d+'_yes_'+e])==n for d in ('up','down') for e in ('min','max'))
        ask,bid,tick=map(F,(r['ask'],r['later_bid'],r['tick']))
        near(gross(ask,bid),F(r['gross_pct']))
        near(net(ask,bid),F(r['net_pct']))
        assert ask%tick==bid%tick==0 and F(r['minimum'])>F('.82')
        floor=ask/F('.998')
        floor_ticks=-(-floor//tick)
        assert net(ask,(floor_ticks-1)*tick)<0<=net(ask,floor_ticks*tick)
        votes[r['base']]=dict(yes=n,mask=''.join('1' if v=='YES'else '0'for v in bits),
            gross_pp=gross(ask,bid),net_pp=net(ask,bid),break_even_bid=floor_ticks*tick,
            bid_ticks_above_floor=bid//tick-floor_ticks,breakeven_fee_bp=10000*(1-ask/bid))
    near(mean(v['net_pp'] for v in votes.values()),t['outcomes']['flags']['overall']['net'])
    row,=t['timing_rows']
    top=max(flags,key=lambda r:int(r['yes']))
    assert sum(r['yes']==top['yes'] for r in flags)==1
    assert row['base']==top['base'] and row['quote']==top['quote'] and row['team']==top['team']
    assert row['ask']==F(top['ask']) and row['sale']['value']==F(top['later_bid'])
    start=row['decision']
    assert 0<=start-stamp(top['decision_utc'])<F('.001')
    assert row['at']==stamp(top['market_utc']) and row['sale']['at']==stamp(top['later_market_utc'])
    s={}
    for field,lag in [('delay',60),('sale',900)]:
        record=row[field]
        seen,at=record['receipt']-start,record['at']-start
        assert lag<=at<=lag+90 and at<=seen<=lag+120 and record['status']=='seen'
        s[field]=dict(market_offset_s=at,receipt_offset_s=seen,stamp_age_s=seen-at)
    exit=row['sale']['value']
    r0=net(row['ask'],exit)
    r1=net(row['delay']['value'],exit)
    near(r0,row['original']['net'])
    near(r1,row['delayed']['net'])
    near(r1-r0,row['difference'])
    near(row['sale']['at']-row['at'],row['original_span'])
    near(row['sale']['at']-row['delay']['at'],row['delayed_span'])
    return dict(labels=VOTES,flags=votes,decision_age_s=start-row['at'],timing=s,
      original_span_s=row['original_span'],delayed_span_s=row['delayed_span'],delta_pp=r1-r0,
      price_support='One launch. No eligible nine or both-sided in-book flag. No unaffiliated control.',
      limitations='No raw histories, tick-scale reconstructions, first-valid selection or independent order evidence.')
def five(public,floor,flags):
    prior=read()
    b=(ROOT/'floors-04.json').read_bytes()
    assert sha256(b).hexdigest()=='a9261708308b969e487f4f422057219e69a797498590860edbd0c517f6b3b09b'
    g=json.loads(b,parse_float=F)
    assert public['sources']==floor['sources'] and public['sources'][:8]==prior['sources']==g['sources']
    assert len(set(public['sources']))==10 and public['records'][:len(prior['records'])]==prior['records']
    assert floor['by_slot'][:4]==g['by_slot']
    new=public['records'][len(prior['records']):]
    assert all(r['slot']==4 for r in new)
    groups={}
    for comp in public['comparisons']:
        role=comp['comparison']
        rows=[r for r in public['records'] if r['comparison']==role]
        priced=[x for x in rows if x['status']=='priced']
        assert len(rows)==comp['selected'] and len(priced)==comp['paired']
        near(equal(rows),comp['net'])
        groups[role]=dict(total=len(rows),priced=len(priced),new=sum(r['slot']==4 for r in rows),
          net=equal(rows),added_slot=equal([r for r in rows if r['slot']==4]))
    cash=[r for r in public['records'] if r['comparison']=='cash']
    for r in cash:
        assert r['minimum']>F('.82')
        near(net(r['ask'],r['later_bid']),r['net'])
    delta={}
    for key in ('all','voting','tracking','flagged'):
        out=floor[key]
        assert out['obs']==out['above'] and out['unknown']==out['within']==0
        delta[key]={f:out[f]-g[key][f] for f in ('obs','pairs','assets')}
    assert delta['all']['obs']==floor['by_slot'][-1]['obs']
    assert floor['flagged']['obs']==sum(r['count'] for r in public['records'] if r['comparison']=='rank')
    # For overlapping symbols separate difference in exits from difference in entry levels.
    # Exact symmetric arithmetic allocates cross-term equally.
    contributions={}
    for flag in flags:
        symbol=flag['base']+flag['quote']
        old,=[r for r in cash if r['slot']==4 and r['asset']==symbol]
        a,b=old['ask'],old['later_bid']
        c,d=F(flag['ask']),F(flag['later_bid'])
        entry=F('49.9')*(b+d)*(1/c-1/a)
        exit=F('49.9')*(1/a+1/c)*(d-b)
        assert entry+exit==net(c,d)-net(a,b)
        contributions[symbol]=dict(first_ask=a,next_ask=c,first_bid=b,next_bid=d,
          net_gap_pp=entry+exit,ask_effect_pp=entry,later_bid_effect_pp=exit)
    return dict(new_memberships=len(new),new_priced=sum(x['status']=='priced'for x in new),
                counts=delta,groups=groups,support=support(cash),overlap=contributions,
                caveat='Different windows with common names. The arithmetic attribution is descriptive only.')

if __name__=='__main__':
    t,flags,p,f=get(ROOT)
    report=dict(verified=FILES,clock=timing(t,flags),neighbor=five(p,f,flags))
    buf=(json.dumps(report,indent=2,default=float)+'\n').encode()
    path=HOME/'closed-05-tick-01.json'
    if path.exists():assert path.read_bytes()==buf
    else:
        with path.open('xb')as out:out.write(buf)
    print(sha256(buf).hexdigest())
    d=json.loads(buf)
    print(d['clock'])
    print(d['neighbor']['overlap'],d['neighbor']['groups']['cash'],d['neighbor']['groups']['random'])
