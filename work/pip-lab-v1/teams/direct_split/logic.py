"""Independent aggregation of already validated, public market ballots."""
from collections import Counter,defaultdict
from fractions import Fraction
import hashlib
import json
import math

ROLES=('WHALE_TRACKER','DEV_WATCHER','RUG_GUARD','X_SENTIMENT','VOLUME_ANALYST',
       'LIQUIDITY_WARDEN','TG_SCANNER','MIGRATION','POSITION_SIZER','SNIPER_EXEC',
       'EXIT_MANAGER','MACRO_CHIEF')
MANDATORY={'RUG_GUARD','MACRO_CHIEF','DEV_WATCHER','MIGRATION','POSITION_SIZER',
           'SNIPER_EXEC','LIQUIDITY_WARDEN','EXIT_MANAGER'}
RISK={'MACRO_CHIEF','RUG_GUARD'}
FLOW={'WHALE_TRACKER','VOLUME_ANALYST'}
WAIT={'X_SENTIMENT','DEV_WATCHER','TG_SCANNER'}
LABELS=('direct','wrapped','other_pump','other_venue')
VERSION='strength-pool-v1'
INTERVALS=((1798413000,1798414200),(1798414200,1798419600),(1798419600,1798425000),
           (1798425000,1798430400),(1798430400,1798435800))


def demand(ok,label):
    if not ok:
        raise ValueError(label)


def encoding(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()


def digest(body):
    return hashlib.sha256(body).hexdigest()


def category(pool,assets):
    if pool[3]!='pumpswap':
        return 'other_venue'
    return assets.get(pool[2],'other_pump')


def rational(number):
    demand(type(number) in (int,float) and math.isfinite(number),'number')
    return Fraction(str(number))


def bound(raw,label):
    """Independent boolean version of the full quote and rate-binding criteria."""
    if label not in ('direct','wrapped'):
        return False
    try:
        q=raw['evidence']
        if q['quote_full'] is not True or q['quote_status']!='verified' or q['dex_id']!='pumpswap':
            return False
        if q['mint']!=q['quote_mint_in_scope'] or q['pair']!=q['quote_pool']:
            return False
        opening,closing,at=(rational(z) for z in (q['quote_at'],q['exit_quote_at'],raw['at']))
        if not (1<=opening<=closing<=at<=23000000000 and closing-opening<=12 and at-opening<=60):
            return False
        quantities=[q[k] for k in ('entry_quote_raw','tokens_quote_raw','return_quote_raw')]
        if not all(type(n) is int and 1<=n<2**64 for n in quantities):
            return False
        amount=Fraction(quantities[0],1_000_000)
        plan=raw['plan']
        if rational(plan['amount'])!=amount or ('amount' in raw and rational(raw['amount'])!=amount):
            return False
        scale=q.get('mint_decimals')
        return (scale is None or type(scale) is int and 0<=scale<=255) and (
            0<=rational(q['impact_pct'])<=1 and 0<=rational(plan['gas_usd'])<=Fraction(1,10)
            and Fraction(199,200)<=rational(q['quote_usdc_price'])<=Fraction(201,200))
    except (KeyError,TypeError,ValueError,OverflowError):
        return False


def numeric(v):
    return type(v) in (int,float) and math.isfinite(v)


def coverage(series,field):
    values=('price','depth') if field=='observed_at' else ('top','largest','mint_disabled','freeze_disabled','safe')
    last=series[-1][field]
    if not numeric(last):
        return False,False
    marks={}
    for point in series:
        stamp=point[field]
        if not numeric(stamp) or not (0<=point['at']-stamp<=120 and 0<=last-stamp<=3600):
            continue
        record=tuple((type(point[k]),point[k]) for k in values)
        if stamp in marks and marks[stamp]!=record:
            return False,False
        marks[stamp]=record
    if last not in marks or len(marks)<3 or last-min(marks)<600:
        return False,False
    matched=False
    if field=='observed_at':
        matched=any(300<=last-middle<=600 and any(300<=middle-start<=600 for start in marks)
                    for middle in marks)
    return True,matched


def observe(item,points):
    cur=item['cur']
    window=[v for v in points if 0<=cur['at']-v['at']<=3600]
    events=window+[cur]
    ordered=all(a['cycle']<b['cycle'] and a['at']<b['at'] for a,b in zip(events,events[1:]))
    body=dict(version=VERSION,history=dict(previous=window,current=cur,verified=True,flagged=item['flagged']))
    clean=ordered and digest(encoding(body))==item['digest']
    prices,intervals=coverage(events,'observed_at') if clean else (False,False)
    audits=coverage(events,'audit_at')[0] if clean else False
    yes=item['yes']
    relaxed=yes|item['waiting']
    qualified=len(yes)>=10 and not MANDATORY-yes
    possible=len(relaxed)>=10 and not MANDATORY-relaxed
    return dict(history_consistent=clean,three_prices=prices,paired_intervals=intervals,three_audits=audits,
                times_present=audits and intervals and prices,both_veto_yes=not RISK-yes,
                actual_pattern=qualified,stored_approvals=item['approved'],timing_ceiling=possible,
                new_ceiling=possible and not qualified,smart_and_volume=not FLOW-yes,waiting_all=len(item['waiting'])==3)


def retain(items,issues,start,stop):
    events=sorted(items,key=lambda v:(v['at'],v['cycle']))
    counts=Counter((v['pool'][0],v['cycle']) for v in events)
    excluded=Counter(issues)
    result=[]
    prior=defaultdict(list)
    for event in events:
        pool=event['pool']
        if counts[pool[0],event['cycle']]!=1:
            excluded['duplicate']+=1
            continue
        if start<=event['at']<stop:
            if event['market']:
                result.append((event,observe(event,prior[pool])))
            else:
                excluded['other_roster']+=1
        prior[pool].append(event['observed'])
    return result,dict(excluded)


def visit_stats(pairs):
    n=len(pairs)
    histogram=Counter(len(v['yes']) for v,_ in pairs)
    totals={k:sum(flags[k] for _,flags in pairs) for k in (
        'history_consistent','three_prices','paired_intervals','three_audits','times_present',
        'both_veto_yes','actual_pattern','stored_approvals','timing_ceiling','new_ceiling',
        'smart_and_volume','waiting_all')}
    return dict(rows=n,pools=len({v['pool'] for v,_ in pairs}),cycles=len({v['cycle'] for v,_ in pairs}),
                histogram=[histogram[m] for m in range(13)],best=max(histogram,default=None),
                best_full=max((len(v['yes']) for v,_ in pairs if v['yes']>=MANDATORY),default=None),
                negative={role:n-sum(role in v['yes'] for v,_ in pairs) for role in ROLES},
                waiting={role:sum(role in v['waiting'] for v,_ in pairs) for role in WAIT},**totals)


def group(pairs):
    support=Counter(role for v,_ in pairs for role in v['yes'])
    identity=set()
    first=[]
    for v,flags in pairs:
        if v['pool'] not in identity:
            first.append((v,flags))
            identity.add(v['pool'])
    n=len(pairs)
    tally=[len(v['yes']) for v,_ in pairs]
    data=dict(reviews=n,pools=len(identity),clean=sum(f['history_consistent'] for _,f in pairs),
              bound=sum(v['bound'] for v,_ in pairs),migration=support['MIGRATION'],
              both_risk=sum(RISK<=v['yes'] for v,_ in pairs),both_flow=sum(FLOW<=v['yes'] for v,_ in pairs),
              ten=sum(x>=10 for x in tally),mandatory=sum(MANDATORY<=v['yes'] for v,_ in pairs),
              approvals=sum(v['approved'] for v,_ in pairs),best=max(tally,default=0),
              yes={role:support[role] for role in ROLES})
    extra=dict(first=len(first),repeats=n-len(first),first_bound=sum(v['bound'] for v,_ in first),
               first_clean=sum(f['history_consistent'] for _,f in first),
               first_approved=sum(v['approved'] for v,_ in first),
               ten_and_mandatory=sum(len(v['yes'])>=10 and MANDATORY<=v['yes'] for v,_ in pairs),
               clean_and_bound=sum(v['bound'] and f['history_consistent'] for v,f in pairs))
    demand(extra['first']==data['pools'] and sum(tally)==sum(data['yes'].values()),'category checks')
    demand(data['approvals']<=extra['ten_and_mandatory']<=min(data['ten'],data['mandatory']),'approvals')
    return data,extra


def aggregate(items,issues,period):
    start,stop=INTERVALS[period]
    pairs,excluded=retain(items,issues,start,stop)
    times=[start]+[r['at'] for r,_ in pairs]+[stop]
    public=dict(start=start,end=stop,excluded=excluded,all=visit_stats(pairs),
                seven=visit_stats([(r,z) for r,z in pairs if len(r['yes'])>=7]),
                mandatory_except_holder=visit_stats([(r,z) for r,z in pairs if MANDATORY-{'DEV_WATCHER'}<=r['yes']]),
                largest_absence_seconds=math.ceil(max(v-u for u,v in zip(times,times[1:]))))
    split,extra={},{}
    for label in LABELS:
        split[label],extra[label]=group([(v,flags) for v,flags in pairs if v['category']==label])
    union=public['all']
    for field,expected in [('reviews',union['rows']),('pools',union['pools']),('clean',union['history_consistent']),
                           ('both_risk',union['both_veto_yes']),('both_flow',union['smart_and_volume']),
                           ('ten',sum(union['histogram'][10:])),('approvals',union['stored_approvals'])]:
        demand(sum(x[field] for x in split.values())==expected,'margins')
    demand(sum(x['ten_and_mandatory'] for x in extra.values())==union['actual_pattern'],'joint margin')
    demand(max(x['best'] for x in split.values())==(union['best'] or 0),'vote maximum')
    for role in ROLES:
        demand(sum(x['yes'][role] for x in split.values())+union['negative'][role]==union['rows'],'roster')
    return public,split,extra


def equal(a,b):
    demand(type(a) is type(b),'field type')
    if type(a) is dict:
        demand(a.keys()==b.keys(),'fields')
        return sum(equal(a[k],b[k]) for k in a)
    if type(a) is list:
        demand(len(a)==len(b),'array')
        return sum(equal(x,y) for x,y in zip(a,b))
    demand(a==b,'field value')
    return 1
