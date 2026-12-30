"""Independent verifier for the sealed price-tick protocol. Offline and synthetic by default."""
from collections import Counter,defaultdict
from datetime import datetime
from decimal import Decimal,Context,localcontext
from fractions import Fraction as F
from itertools import product
from hashlib import sha256
import json,math
from reachable_votes import HOME,spot,teams,pure,HASHES
parser=pure('tick_public_parser','data/spot_public.py')
VERSION='85b8f1f938a9ccc213589e936f9a327a98368546a64c2ec775e5912963222276'
assert sha256((HOME.parent/'architecture'/'tick'/'Method.md').read_bytes()).hexdigest()==VERSION
MODES=('even','away','truncate')
SCENARIOS=('price','daily','full')
def demand(condition,why):
    if not condition:raise ValueError(why)
def rational(x):
    demand(type(x)in (str,int,Decimal) and parser._DECIMAL.fullmatch(str(x)),'numeric syntax')
    return F(str(x))
def represent(x):
    with localcontext(Context(prec=256)):
        y=Decimal(x.numerator)/Decimal(x.denominator)
    assert F(y)==x
    return format(y,'f')
def fmt(x,scale,how):
    """Round an exact rational directly to decimal units, including negative ties."""
    units=x*10**scale
    n,r=divmod(abs(units.numerator),units.denominator)
    if how!='truncate' and (2*r>units.denominator or
                           2*r==units.denominator and (how=='away' or n%2)):n+=1
    digits=str(n).zfill(scale+1)
    return ('-' if n and x<0 else '')+(digits if scale==0 else digits[:-scale]+'.'+digits[-scale:])
def compatible(x,raw):
    observed=rational(raw)
    places=len(str(raw).partition('.')[2])
    possible=tuple(mode for mode in MODES if F(fmt(x,places,mode))==observed)
    return places,possible
def grids(raw,meta):
    f=[r for r in meta['filters'] if r.get('filterType')=='PRICE_FILTER']
    demand(len(f)==1 and raw['symbol']==meta['symbol'],'metadata')
    t,lbound,ubound=(rational(f[0][key])for key in ('tickSize','minPrice','maxPrice'))
    demand(t>0 and min(lbound,ubound)>=0,'tick')
    p,o,l,h,b,a,z,v,q=(rational(raw[k])for k in ('lastPrice','openPrice','lowPrice','highPrice',
                        'bidPrice','askPrice','lastQty','volume','quoteVolume'))
    proposed=(p-t,p+t)
    demand(all(x>0 and x%t==0 for x in (o,l,h,b,a,p,*proposed)),'off grid')
    demand(all(x>=lbound and (ubound==0 or x<=ubound) for x in (p,*proposed)),'price limits')
    demand(l<p<h and l<=o<=h and l<=p-t<=p+t<=h and b<a,'range or book')
    demand(float(p-t)<float(p)<float(p+t),'collapsed')
    demand(type(raw['count'])is int and raw['count']>1 and 0<z<v,'residual quantity')
    demand(l*(v-z)<=q-z*p<=h*(v-z),'residual turnover')
    demand(rational(raw['priceChange'])==p-o,'open')
    d,dm=compatible(100*(p-o)/o,raw['priceChangePercent'])
    w,wm=compatible(q/v,raw['weightedAvgPrice'])
    demand(dm and wm,'rounding')
    cases={}
    for daily,avg in product(dm,wm):
        pair=[]
        for x in proposed:
            qq=q+z*(x-p)
            last=dict(raw,lastPrice=represent(x))
            day=dict(last,priceChange=represent(x-o),priceChangePercent=fmt(100*(x-o)/o,d,daily))
            full=dict(day,quoteVolume=represent(qq),weightedAvgPrice=fmt(qq/v,w,avg))
            pair.append((last,day,full))
        cases[daily,avg]=pair
    both=sum(b<=x<=a for x in proposed) if b<=p<=a else 0
    return both,cases

def same_at_zero(raw,market,at):
    """Every compatible zero-shift representation must exactly replay the parsed snapshot."""
    p,o,v,q=(rational(raw[k]) for k in ('lastPrice','openPrice','volume','quoteVolume'))
    d,dm=compatible(100*(p-o)/o,raw['priceChangePercent'])
    w,wm=compatible(q/v,raw['weightedAvgPrice'])
    demand(dm and wm,'incompatible baseline')
    original=parser._spot(raw,market,at)
    representations={(fmt(100*(p-o)/o,d,a),fmt(q/v,w,b))for a,b in product(dm,wm)}
    for signed,average in representations:
        baseline=dict(raw,lastPrice=represent(p),priceChange=represent(p-o),quoteVolume=represent(q),
                      priceChangePercent=signed,weightedAvgPrice=average)
        demand(original==parser._spot(baseline,market,at),'zero-shift discrepancy')
    return len(dm)*len(wm)

def lookback(arrivals,now,market_time):
    # In collection order. Never sort conflicting observations into validity.
    h=[]
    for receipt,at,value in arrivals:
        if not (receipt<now and market_time-2400<=at<market_time):continue
        demand(math.isfinite(value) and value>0,'invalid history')
        if h and at==h[-1][0]:
            demand(value==h[-1][1],'conflicting history')
            continue
        demand(not h or at>h[-1][0],'reversed history')
        h.append((at,value))
    return tuple(h[-43:])

def direct(s,team,btc,h):
    # Recompute each completed vote from its predicates independent of rendered reasons.
    r=spot._RULES[team]
    required=btc.pct24>=r.btc_floor_pct and 100*(s.high-s.low)/s.vwap<=r.range_pct
    rel=(F(str(s.ask))-F(str(s.bid)))*20000/(F(str(s.bid))+F(str(s.ask)))
    mid=(s.ask+s.bid)*.5
    liquid=(float(rel)<=r.spread_bps and min(s.bid_usd,s.ask_usd)>=r.side/5
            and abs(s.price-mid)*10000/mid<=3*r.spread_bps and
            s.volume>=r.turnover/5 and s.trades>=r.trades/5)
    m=[]
    for length in (300,900):
        t=s.at
        for at,v in reversed(h):
            if t-at>150:break
            t=at
            if s.at-at>=length:
                demand(s.at-at<=length+90,'history window')
                m.append(0<100*(s.price-v)/v<=r.rise_pct*(.2 if length==300 else .4))
                break
        demand(len(m)==(1 if length==300 else 2),'missing anchor')
    return (required,liquid,s.volume>=r.turnover,s.trades>=r.trades,s.pct24>0,
            100*(s.price-s.low)/(s.high-s.low)>=55,s.price>s.vwap,100*(s.price-s.low)/s.low<=r.rise_pct,
            s.bid_usd>=r.side,s.ask_usd>=r.side,*m)
def ballot(s,team,btc,h,now):
    b=s if s.base=='BTC' else btc
    panel=spot.evaluate(s,team,b,h,now)
    if panel['waiting']:return None
    mask=tuple(x['vote']=='YES'for x in panel['votes'])
    assert direct(s,team,b,h)==mask and panel['passed']==passed(mask)
    return mask
def passed(mask):
    return mask[0] and mask[1] and sum(mask)>=10
def change(mask,alternative):
    return {spot.AGENTS[i]for i in range(12)if mask[i]!=alternative[i]}
def measure(baseline,variants):
    base=passed(baseline)
    pairs=set(variants)
    changes=[change(baseline,m) for pair in pairs for m in pair]
    # A full voting disagreement is stricter than a disagreement on pass status.
    transitions={tuple(passed(m)!=base for m in pair)for pair in pairs}
    directional={('both'if x and y else 'down'if x else 'up'if y else 'neither')for x,y in transitions}
    status=next(iter(directional)) if len(directional)==1 else 'ambiguous'
    return dict(state=status,passes_disagree=len(transitions)>1,ballots_disagree=len(pairs)>1,
                any_change_lower=all(any(m!=baseline for m in pair)for pair in pairs),
                any_change_upper=any(changes),max_changed=max(map(len,changes)),
                moved=sorted(set.union(*changes)),
                loss_or_gain_lower=all(any(a)for a in transitions),loss_or_gain_upper=any(any(a)for a in transitions),
                votes=sorted([[''.join(str(int(v))for v in m)for m in pair]for pair in pairs]))

def classify(slot,raw,meta,market,at,now,btc,history):
    s=parser._spot(raw,market,at)
    team=teams.team_for(s.base)
    summary=dict(slot=slot,team=team,symbol=s.symbol,base=s.base,quote=s.quote,ask=s.ask,
                 minimum=s.minimum,at=at,decision=now,cohort='unready')
    if team not in spot._RULES:return dict(summary,reason='tracking only')
    try:h=lookback(history,now,at)
    except ValueError as ex:return dict(summary,reason=str(ex))
    mask=ballot(s,team,btc,h,now)
    if mask is None:return dict(summary,reason='incomplete')
    clear=mask[0] and mask[1]
    yes=sum(mask)
    group='flag'if passed(mask)else 'nine'if clear and yes==9 else 'other'
    summary.update(yes=yes,clear=clear,cohort=group,mask=''.join(str(int(v))for v in mask))
    try:
        inbook,cases=grids(raw,meta)
        assert same_at_zero(raw,market,at)==len(cases)
        seen={}
        v=defaultdict(list)
        for mode,pair in cases.items():
            ballot_pair=[]
            for side in pair:
                masks=[]
                for updated in side:
                    identifier=tuple(updated[k]for k in ('lastPrice','priceChangePercent','quoteVolume','weightedAvgPrice'))
                    if identifier not in seen:
                        modified=parser._spot(updated,market,at)
                        new=ballot(modified,team,btc,h,now)
                        demand(new is not None,'revised ballot incomplete')
                        seen[identifier]=new
                    masks.append(seen[identifier])
                ballot_pair.append(masks)
            for key,test in zip(SCENARIOS,zip(*ballot_pair)):
                v[key].append(test)
        summary.update(inbook=inbook,combinations=len(cases),
                       results={key:measure(mask,variants) for key,variants in v.items()})
    except (ValueError,IndexError,TypeError,KeyError,ArithmeticError)as ex:
        summary.update(reason=str(ex) or 'revised parser')
    return summary
def outcome(record,points):
    if record['cohort']not in ('flag','nine'):return None
    for fetched,stamp,symbol,team,bid in points:
        if symbol!=record['symbol']or team!=record['team']:continue
        if not 900<=stamp-record['decision']<=1080:continue
        if not stamp<=fetched<=record['decision']+1120:continue
        if type(bid)not in (float,int)or not math.isfinite(bid) or bid<=0:continue
        ratio=bid/record['ask']
        return dict(receipt=fetched,stamp=stamp,bid=bid,gross=ratio-1,net=.998*ratio-1)
    return None
def frac(n,d):return n/d if d else None
def mean(v):return frac(math.fsum(v),len(v))

def frame(tick,meta,local_records):
    slot=tick['n']
    if tick['status']!='ready':return dict(slot=slot,why=tick['status'],rows=[])
    demand(meta['status']=='ready' and meta['n']==slot//3,'wrong metadata')
    now=tick['received']
    demand(0<now-meta['received']<3600,'metadata expired')
    raw=tick['data']['rows']
    filters=meta['data']['rows']
    counts=Counter(item['symbol']for item in raw)
    pool={}
    skips=Counter()
    for x in raw:
        s=x['symbol']
        if counts[s]!=1:skips['duplicate']+=1;continue
        if s not in filters:skips['metadata']+=1;continue
        rec=filters[s]
        clock=x.get('closeTime')
        if type(clock)is not int or not (now-120)*1000<=clock<=now*1000:
            skips['clock']+=1
            continue
        try:obs=parser._spot(x,rec['market'],clock/1000)
        except (ValueError,ArithmeticError,TypeError,KeyError):
            skips['parser']+=1
            continue
        demand(obs.base+obs.quote==obs.symbol and obs.symbol==s,'wrong metadata identity')
        pool[s]=obs,x,rec
    selected={}
    for name,(obs,_,_) in pool.items():
        rank=(obs.volume,obs.quote=='USDC',name)
        selected[obs.base]=max(selected.get(obs.base,rank),rank)
    anchors=defaultdict(list)
    later=defaultdict(list)
    for item in local_records:
        if item['status']!='ready':continue
        receipt=item['received']
        for s,team,at,p,bid,a in item['data']['rows']:
            if s not in pool:continue
            if receipt<now:
                anchors[s,team].append((receipt,at,p))
            elif receipt<=now+1120 and 0<bid<a:later[s,team].append((receipt,at,s,team,bid))
    rows=[]
    for base,(vol,tie,s)in sorted(selected.items()):
        obs,x,f=pool[s]
        team=teams.team_for(base)
        ref=pool.get('BTC'+obs.quote,(None,))[0]
        filters0=[]if not f.get('grid') else [dict(f['grid'],filterType='PRICE_FILTER')]
        record=classify(slot,x,dict(symbol=s,filters=filters0),f['market'],obs.at,now,ref,anchors[s,team])
        record['mark']=outcome(record,later[s,team])
        rows.append(record)
    assert sum(skips.values())+len(pool)==len(raw)
    return dict(slot=slot,rows=rows,total=len(raw),valid_pairs=len(pool),selected=len(selected),discarded=dict(skips))
def state(r,model,strict=False):
    if 'results'not in r:return 'unsupported'
    v=r['results'][model]
    if strict and v['ballots_disagree']:return 'ambiguous'
    return v['state']
def tally_set(rows,model,slots,strict=False):
    byslot=defaultdict(Counter)
    patches=[]
    for r in rows:
        byslot[r['slot']][state(r,model,strict)]+=1
        if 'results'in r:patches.append(r['results'][model])
    def one(hist):
        n=sum(hist.values())
        m=hist['down']+hist['up']+hist['both']
        k=m+hist['neither']
        return dict(total=n,supported=n-hist['unsupported'],resolved=k,changed=m,
                    fraction=frac(m,k),lower=frac(m,n),upper=frac(m+n-k,n),states=dict(hist))
    detail={slot:one(byslot[slot]) for slot in slots}
    out=one(sum(byslot.values(),Counter()))
    out.update(equal_time=mean([x['fraction']for x in detail.values() if x['fraction']is not None]),
               symbols=len(set(x['symbol']for x in rows)),assets=len(set(x['base']for x in rows)),
               times=sum(bool(x['total'])for x in detail.values()),by_slot=detail,
               any_vote_change_min=sum(x['any_change_lower']for x in patches),
               any_vote_change_max=sum(x['any_change_upper']for x in patches),
               max_votes_changed=max((x['max_changed']for x in patches),default=None),
               which_votes_differ=dict(Counter(k for x in patches for k in x['moved'])),
               disputed_masks=sum(x['ballots_disagree']for x in patches))
    return out

def prices(rows):
    groups=defaultdict(list)
    for r in rows:
        x=state(r,'full')
        bucket='sensitive'if x in ('up','down','both')else 'stable'if x=='neither'else x
        groups[bucket].append(r)
    result={}
    for k,items in groups.items():
        by_slot=defaultdict(list)
        for r in items:
            if r.get('mark'):by_slot[r['slot']].append(r['mark'])
        total=sum(len(v) for v in by_slot.values())
        info=dict(count=len(items),reported=total,missing=len(items)-total,times=len(by_slot),
                  above_minimum_budget=sum(r['minimum']is not None and r['minimum']>.82 for r in items),
                  unknown_minimum=sum(r['minimum']is None for r in items))
        for measure0 in ('net','gross'):
            info[measure0]=dict(positive=sum(m[measure0]>0 for v in by_slot.values()for m in v),
                     equal_time_mean=mean([mean([m[measure0]for m in v])for v in by_slot.values()]))
        result[k]=info
    return result
def aggregate(frames):
    ids=[x['slot']for x in frames]
    demand(len(ids)==len(set(ids)),'duplicate slot')
    rows=[v for x in frames for v in x['rows']]
    demand(len(rows)==len({(x['base'],x['slot'])for x in rows}),'multiple preferred symbols')
    flags=[x for x in rows if x['cohort']=='flag']
    nines=[x for x in rows if x['cohort']=='nine']
    complete=[x for x in rows if x['cohort']!='unready']
    samples=dict(flags=flags,nines=nines,other=[x for x in complete if x['cohort']=='other'])
    for n in (10,11,12):
        samples[f'yes{n}']=[x for x in flags if x['yes']==n]
    for n in (0,1,2):
        samples[f'in_book{n}']=[x for x in flags if x.get('inbook')==n]
    return dict(start_count=len(frames),selected=len(rows),complete=len(complete),
                incomplete=dict(Counter(x['reason']for x in rows if x['cohort']=='unready')),
                unsupported=dict(Counter(x['reason']for x in complete if 'reason'in x)),
                scores=dict(Counter(x['yes']for x in complete)),
                vetoed=sum(not x['clear']for x in complete),
                cohorts={k:{model:tally_set(v,model,ids)for model in SCENARIOS}for k,v in samples.items()},
                strict_disagreement=tally_set(flags,'full',ids,True),
                marks=dict(flags=prices(flags),nines=prices(nines)))
