"""Count observed votes, reconstructed market evidence and size gaps separately."""
from fractions import Fraction as F
from collections import Counter,defaultdict

ROLES='WHALE_TRACKER DEV_WATCHER RUG_GUARD X_SENTIMENT VOLUME_ANALYST LIQUIDITY_WARDEN TG_SCANNER MIGRATION POSITION_SIZER SNIPER_EXEC EXIT_MANAGER MACRO_CHIEF'.split()
WALLET=set(('POSITION_SIZER','SNIPER_EXEC','EXIT_MANAGER'))
ORDER='rug migrated macro chart holder two_plus verified impact cost liquidity actual_macro'.split()
SIZES={420000:500000,620000:750000,820000:820000}
CATS='missing skipped unsupported invalid_quote size_unknown partial_impact impact cost no_mark possible'.split()
def need(b,why='counts'):
    if not b:raise ValueError(why)
def fits(desired,size,rate):
    need(type(desired)is int and desired in SIZES and type(size)is int and size==SIZES[desired],'principal')
    factor=F(1)if rate is None else F(str(rate))
    need(F('.995')<=factor<=F('1.005'),'USDC rate')
    equal=size==desired
    return equal,equal and size*max(1,factor)+3100<=820000

def tally(items):
    stages=['start',*ORDER]
    counts=dict.fromkeys(stages,0)
    pools={k:set() for k in stages}
    yes=dict.fromkeys(ROLES,0)
    tally=Counter()
    both=Counter()
    eligible=Counter()
    complete=Counter()
    masks=Counter()
    amounts={}
    n=0
    for item in items:
        n+=1
        votes=item['votes'];bits=item['bits']
        need(not votes & WALLET and votes<=set(ROLES) and len(votes)<=9,'wallet or unknown role')
        tally[str(len(votes))]+=1
        for role in votes:yes[role]+=1
        need(all(type(bits[k]) is bool for k in ORDER))
        for code,name in [('actual_macro','MACRO_CHIEF'),('rug','RUG_GUARD'),('migrated','MIGRATION'),('liquidity','LIQUIDITY_WARDEN')]:
            need(bits[code]==(name in votes),'recorded vote')
        tracker='cleared'if bits['rug']and bits['actual_macro']else'rug_veto'if not bits['rug']and bits['actual_macro']else'macro_veto'if bits['rug']else'both_veto'
        both[tracker]+=1
        trade=item['price']
        need(trade in CATS)
        selected=all(bits[k] for k in ORDER[:6])
        exact=selected and bits['verified'] and bits['impact'] and bits['cost']
        strict=exact and bits['liquidity']and bits['actual_macro']
        if selected:eligible[trade]+=1
        if item['pair']:complete[trade]+=1
        optional=item['optional']
        need(type(optional)is int and 0<=optional<=4 and (optional>=2)==bits['two_plus'])
        if all(bits[k]for k in ORDER[:5]):masks[str(optional)]+=1
        need((trade=='possible')==all(bits[k] for k in ORDER[6:9]))
        for stage in stages:
            if stage!='start'and not bits[stage]:break
            counts[stage]+=1
            if item['identity']is not None:pools[stage].add(item['identity'])
        for condition,op in [('all_pairs',item['pair']),('modeled',exact),('strict',strict)]:
            store=amounts.setdefault(condition,Counter())
            if not op:continue
            need(item['pair'],'missing pair')
            target=item['desired'];actual=item['size']
            same,room=fits(target,actual,item['rate'])
            store['quotes']+=1
            store[str(target)]+=1
            store['same' if same else 'different']+=1
            if room:store['fits']+=1
    for key in ('all_pairs','modeled','strict'):amounts.setdefault(key,Counter())
    return dict(n=n,stages=counts,markets={k:len(v)for k,v in pools.items()},roles=yes,totals=dict(tally),
        risk=dict(both),aligned=dict(eligible),pairs=dict(complete),additional=dict(masks),
        price_sizes={k:dict(v)for k,v in amounts.items()})

def prepare(rows,why,ctx,visit):
    lib=ctx[0];ref=lib.ref
    prior=defaultdict(list)
    seen=set()
    _,clash=lib.s.pairs(rows)
    for r in rows:
        coin=r.coin;mint=coin.mint;key=r.cycle,mint
        if ref.warning(coin):seen.add(mint)
        market=ref.identity(coin) if ref.usable_time(r) else None
        past=[x for x in prior[market] if 0<r.at-x.at<=3600 and x.cycle<r.cycle] if market else []
        bits,_,m=ref.signals(r,past,mint in seen)
        if market:prior[market]=[x for x in prior[market]if r.at-x.at<=3600]+[r]
        size,qty,price=visit.price_event(r,why[key],ctx)
        desired=lib.amounts(coin)[0]
        tag=price.replace(' ','_')
        pair=qty is not None
        if not pair and tag=='impact':tag='partial_impact'
        if pair:
            need(size==coin.entry_quote_raw and qty==coin.tokens_quote_raw and tag in ('impact','cost','possible'))
            if not lib.s.mark(r) or key in clash:tag='no_mark'
        valid=pair and tag!='no_mark'
        risk=bits['two_plus']
        bits.update(liquidity='LIQUIDITY_WARDEN'in r.signals,actual_macro='MACRO_CHIEF'in r.signals,
             verified=valid,impact=valid and tag!='impact',cost=valid and tag=='possible')
        need(risk==(m>=2))
        yield dict(identity=market,votes=r.signals,bits=bits,price=tag,optional=m,pair=pair,
            rate=coin.quote_usdc_price if pair else None,desired=desired,size=size)
