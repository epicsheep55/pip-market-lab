"""View data derived from the verified exact arithmetic. The kit retains the fractions."""
from fractions import Fraction as F
from statistics import mean,median
from math import isfinite
from prices import ok,at,stats

def f(v,k=1):
    if v is None:return None
    ans=float(F(v)*k)
    ok(isfinite(ans))
    return ans

def flags(r):
    a=r['public']
    def one(x):
        return None if x is None else dict(yes=x['yes'],waiting=x['wait'],passed=x['passed'],clear=x['clear'])
    return dict(both=a['both'],entry=one(a['entry']),decision=one(a['decision']))

def clean_stats(obj):
    return {k:f(v)for k,v in obj.items()}
def bands(fee,storage):
    # Exact micro-USDC. The 95% rule accepts equality. The stop and the gain do not.
    gas=F(6129,100000)
    principal=620000
    debit=principal+(fee+storage)*gas
    recovery=F(19,20)*principal+(fee+50000)*gas
    stop=F(17,20)*debit+50000*gas
    ceiling=principal*F(97,100)
    return dict(recovery=-(-recovery//1),stop_min=(stop//1+1 if stop<ceiling else None),gain=(debit+fee*gas)//1+1)

def charge_view(d):
    from fee_limits import aggregate
    out=aggregate(d['rows'])
    for k in ('later','pairs','checked'):
        for j in ('free','low','normal'):
            for t in ('total','trimmed'):
                out[k][j][t]=f(out[k][j][t])
    for case in [out['sums'],*out['omit']]:
        for k in ('normal','low','free'):case[k]=f(case[k])
    return out

def quotes(d):
    s=d['summary']
    grid=[]
    for k,scenario in enumerate(s['cases']):
        times=[]
        targets=bands(scenario['fee'],scenario['storage'])
        ok(scenario['needed']==targets['gain'])
        for r in d['rows']:
            z=r['scenarios'][k]
            v=r['first']
            if v is not None:
                ok(z['gap']==(v>=targets['recovery']) and z['stop']==(targets['stop_min'] is not None and v>=targets['stop_min']))
            times.append(dict(passes=z['bounds'],gap=z['gap'],stop=z['stop'],base=z['base_ok'],
                now=f(z['now_cents']),later=f(z['later_cents']),nominal=f(z['stated_later_cents']),stated_now=f(z['stated_now_cents'])))
        grid.append(dict(fee=scenario['fee'],storage=scenario['storage'],deposit=f(scenario['locked']),fees=f(scenario['fees']),
            bound_clear=scenario['bound_clear'],needed=scenario['needed'],rows=times,**targets,
            later=clean_stats(scenario['later']),immediate=clean_stats(scenario['now']),stated=clean_stats(scenario['stated']),
            paired=clean_stats(scenario['paired_only']),bounded=clean_stats(scenario['within_bounds'])))
    coins=[]
    for x in d['rows']:
        detail=lambda k:dict(reason=x[k]['reason'],status=x[k]['status'],calls=x[k]['requests'],
            impact=[f(v)for v in x[k]['impacts']],measured=x[k]['measured'])
        coins.append(dict(asset=x['asset'],plan=x['planned'][0],last_plan=x['planned'][1],lot=None if x['lot'] is None else str(x['lot']),
            first=x['first'],last=x['last'],stated=x['later_stated'],initial=x['initial_stated'],span=x['gap_seconds'],
            paired=x['paired'],diff=f(x['change']),nominal_diff=f(x['stated_change']),flags=flags(x),
            start=detail('open'),end=detail('later'),labels=x['same_labels']))
    return dict(through=d['through'],halted=d['halted'],calls=s['requests'],lots=s['lots'],immediate=s['immediate'],
        later=s['later'],both=s['complete'],timing=clean_stats(s['timing']),public=[s['public_both'],s['public_known']],
        scenarios=grid,coins=coins)

def value_details(item):
    pct=lambda s: f(s,100)
    if not item:return None
    z={k:pct(item[k])for k in ('leader','gap','equal')}
    z['peers']={k:pct(v)for k,v in item['returns'].items()}
    return z

def timed(d):
    s=d['study']
    result={}
    def box(a):
        return {k:f(v,1 if k in ['wins','n','ahead']else 100)for k,v in a.items()}
    for k,m in s['summary'].items():
        rr=[]
        for r in s['rows'][k]:
            row=dict(name=r['chosen'],stamp=r['first'],state=r['state'],peers=r['eligible'],
                decision=r.get('decision_yes'),entry=r.get('entry_yes'),kept=r['durable'],necessary=r.get('necessary'),
                gates=r.get('gates'),min_entry=r.get('entry_min'),min_exit=r.get('sale_min'),errors=r['errors'],
                before=f(r.get('signal'),100),waiting=f(r.get('delayed'),100),mid=f(r.get('mid'),100),
                cases={rate:value_details(obj)for rate,obj in r.get('cases',{}).items()})
            rr.append(row)
        result[k]=dict(criteria=m['criteria'],blocks=m['complete_blocks'],bad=m['nonpositive'],
            clearing=m['clearing'],flags=box(m['flagged']),common=box(m['joint']),by=[box(x)for x in m['byblock']],
            rates={cost:box(case)for cost,case in m['sensitivity'].items()},rows=rr)
    return dict(n=d['through'],received=sum(x['state']=='ready' for x in d['readings']),paired=s['joint'],groups=result)

def timing_pair(x):
    def side(r):
        return dict(gross=f(r['mean_pct']),net=f(r['net_micro'],F(1,10000)),positive=r['positive'])
    return dict(n=x['n'],first=side(x['initial']),later=side(x['delayed']),improved=x['outperformed'],
        edge=f(x['mean_advantage'],F(1,10000)),trim=f(x['delayed_without_best'],F(1,10000)),
        trim_edge=f(x['advantage_without_best'],F(1,10000)))

def revisit(report,parts):
    s=report['study']
    def point(x):
        info={k:x[k]for k in ['starts','opened','delayed','decision','same','next_rows','loss_reasons','recovery_reasons',
            'matched_sizes','increased','reduced','unchanged','original_macro','next_macro']}
        return dict(info,marked=timing_pair(x['marked']),dual=timing_pair(x['dual']))
    return dict(through=s['through'],complete=s['complete'],passed=s['passed'],tests=s['tests'],
        totals={k:[point(t)for t in v] for k,v in s['groups'].items()},
        blocks=[dict(complete=z['complete'],checks=z['checks'],stamp=at((z['block']-1)*2),
            counts={k:point(v)for k,v in z.get('counts',{}).items()})for z in parts])

def four(d):
    items=[]
    for rec in d['records']:
        rows=[]
        for z in rec['rows']:
            if not z['choice']:continue
            p=z['choice']
            ratio=lambda m:None if not m else f(F(m['bid'])/F(p['ask']))
            rows.append(dict(team=z['team'],symbol=p['symbol'],votes=p['yes'],minimum=f(p['minimum']),floor=p['floor'],
                ratios=[ratio(r)for r in z['marks']],others=len(z['peers'])-1,
                later=sum(r['mark']is not None for r in z['peers'][1:])))
        items.append(dict(stamp=rec['cutoff'],status=rec['status'],rows=rows,stages=rec['stages'],sequence=rec['sequence']))
    s=d['summary']
    def numbers(t):return {k:f(v)for k,v in t.items()}if t else None
    return dict(through=s['through'],picks=s['picks'],floors=s['floors'],periods=items,
        rates={str(r['bps']):dict(timing=r['timing'],ranking=r['ranking'],n=r['n'],m=numbers(r['mean']),
            peers=r['relative_n'],trim=f(r['less_best']),rows=[numbers(p)for p in r['individual']])for r in s['results']})
def view(v):
    return dict(charges=charge_view(v['quotes']),quotes=quotes(v['quotes']),timing=timed(v['timing']),wait=revisit(v['waiting'],v['parts']),four=four(v['hours']))
