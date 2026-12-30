"""Enumerate constructive witnesses for completed public vote masks on synthetic inputs."""
from pathlib import Path
from hashlib import sha256
import json,sys,importlib.util
from types import SimpleNamespace as Record
from itertools import product
HOME=Path(__file__).resolve().parent
BASE=HOME.parents[1]/'pip-marks'
HASHES={}
def pure(name,sub):
    path=BASE/sub
    HASHES[sub]=sha256(path.read_bytes()).hexdigest()
    spec=importlib.util.spec_from_file_location(name,path)
    mod=importlib.util.module_from_spec(spec)
    sys.modules[name]=mod
    spec.loader.exec_module(mod)
    return mod
spot=pure('synthetic_director_votes','agents/spot_panel.py')
teams=pure('synthetic_director_membership','data/spot_teams.py')
assert spot.AGENTS==('MARKET_RISK','LIQUIDITY_DATA','TURNOVER','ACTIVITY','DIRECTION','RANGE_POSITION',
                       'VWAP','OVEREXTENSION','BEST_BID','BEST_ASK','CHANGE_5M','CHANGE_15M')
NOW=90000
def make(base,r,ask,price,bid,opening,lo,hi,vwap,bits):
    assert lo<=opening<=hi and lo<=price<=hi and lo<=vwap<=hi
    return Record(at=NOW,symbol=base+'USDT',base=base,quote='USDT',price=price,ask=ask,bid=bid,
                  low=lo,high=hi,vwap=vwap,pct24=100*(price/opening-1),
                  volume=r.turnover if bits[2] else r.turnover//2,
                  trades=r.trades if bits[3] else r.trades//2,
                  bid_usd=r.side if bits[8] else r.side//2,ask_usd=r.side if bits[9]else r.side//2,
                  minimum=5.0)
def prior(fifteen,five):
    return tuple((NOW-n,fifteen if n>=600 else five) for n in range(900,0,-60))
def tally(s,b,h):
    return spot.evaluate(s,teams.team_for(s.base),b,h,NOW)
def ref(r,broken=False):
    return make('BTC',r,100.01,100,99.99,106 if broken else 100,97,107,101,(True,)*12)
def witness(base,bits,backdrop):
    r=spot._RULES[teams.team_for(base)]
    m,l,t,a,d,y,w,o,b,k,c5,c15=bits
    x=r.rise_pct*(.75 if o else 1.01)
    top=100+(1.5 if y else 2)*x
    if backdrop=='good' and not m or backdrop=='self' and not m and d:
        # Defeat the span component while keeping the other price predicates.
        assert not (y and o)
        x=.75*r.rise_pct if o else .88*r.range_pct
        top=100+(1.4 if y else 2)*r.range_pct
    if backdrop=='self' and not m and not d:
        x=5.99 if o else 11
        top=100+(1.78 if y else 2.2)*x
    p=100+x
    opening=p/.9595 if backdrop=='self' and not m and not d else p+(-.05 if d else .05)
    s=make(base,r,p+(0.01 if l else .2),p,p-(0.01 if l else .2),opening,100,top,
           p+(-.03 if w else .03),bits)
    btc=s if backdrop=='self' else ref(r,backdrop=='bad')
    h=prior(p-.03 if c15 else p,p-.03 if c5 else p)
    return tally(s,btc,h)
def masks(base,backdrop):
    result=set()
    ok=0
    for bits in product((False,True),repeat=12):
        market,direction,position,cap=(bits[i]for i in (0,4,5,7))
        if backdrop=='bad' and market:continue
        if (backdrop=='good' or backdrop=='self' and direction) and position and cap and not market:continue
        p=witness(base,bits,backdrop)
        seen=tuple(v['vote']=='YES' for v in p['votes'])
        assert not p['waiting'] and seen==bits,(base,bits,backdrop,p['votes'])
        assert p['passed']==(bits[0] and bits[1] and sum(bits)>=10)
        ok+=int(p['passed'])
        result.add(bits)
    assert len(result)==dict(good=3584,bad=2048,self=3840)[backdrop]
    assert ok==(0 if backdrop=='bad'else 56)
    return result,dict(constructed=len(result),passing=ok)
def local(base,r):
    def tick(p):
        s=make(base,r,100.01,p,100,100,99.45,100.46,100,(True,)*12)
        return tally(s,ref(r),prior(100,100))
    bid,ask=tick(100),tick(100.01)
    changed=[a['agent'] for a,b in zip(ask['votes'],bid['votes'])if a['vote']!=b['vote']]
    assert (ask['yes'],bid['yes'])==(12,7)
    assert not ask['vetoes'] and not bid['vetoes']
    assert changed==['DIRECTION','RANGE_POSITION','VWAP','CHANGE_5M','CHANGE_15M']
    # A scalar perturbation with all book and historical anchors held fixed.
    center=100+r.rise_pct
    hi=100+(center-.01-100)/.55
    def price(p):
        s=make(base,r,center+.005,p,center-.005,center-.05,100,hi,center-.03,(True,)*12)
        return tally(s,ref(r),prior(center+.02,center+.04))
    steps=[round(center+x,3)for x in (-.06,-.04,-.02,-.005,.01,.03,.05)]
    masks=[]
    for x in steps:
        outcome=price(x)
        assert not outcome['vetoes'] and not outcome['waiting']
        masks.append(''.join('1' if v['vote']=='YES'else '0' for v in outcome['votes']))
    assert len(set(masks))==7
    max_ratio=(10000+3*r.spread_bps)/(10000-3*r.spread_bps)
    assert max_ratio<1+r.rise_pct*.2/100
    assert r.rise_pct/.55<r.range_pct
    return dict(tick_ask=12,tick_bid=7,changed=changed,book_ratio_limit=max_ratio,smaller_return_cap_ratio=1+r.rise_pct*.2/100,
                market_span_bound=r.rise_pct/.55,market_span_limit=r.range_pct,steps=steps,local_masks=masks)
def main():
    results={}
    for k,r in spot._RULES.items():
        base=min(a for a in teams._SYMBOLS[k] if a!='BTC' and teams.team_for(a)==k)
        passed,y=masks(base,'good')
        failed,n=masks(base,'bad')
        assert len(passed|failed)==4096
        results[k]=dict(base=base,btc_clears=y,btc_fails=n,either=len(passed|failed),local=local(base,r))
    _,selfbtc=masks('BTC','self')
    out={'sources':HASHES,'order':spot.AGENTS,'groups':results,'btc_self':selfbtc,
         'scope':'Constructive synthetic classifier inputs. No WAIT in masks. No prevalence, execution or probability estimate.'}
    b=(json.dumps(out,indent=2)+'\n').encode('utf-8')
    dest=HOME/'reachable-votes.json'
    if dest.exists():assert dest.read_bytes()==b
    else:
        with dest.open('xb')as h:h.write(b)
    print(len(results),'groups',sum(v['btc_clears']['constructed']+v['btc_fails']['constructed'] for v in results.values())+selfbtc['constructed'],'synthetic witnesses')
    print('BTC',selfbtc,'seven local states across each group, one-tick score 12 to 7')
if __name__=='__main__':main()
