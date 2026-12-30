"""Independent historical comparisons, no joining of separate accounts."""
from collections import defaultdict
import csv
from statistics import median
from study import D, BASE, TARGET, EPS, ZERO, POLICIES, COSTS, OLD, require

def money(x):
    return float(round(x,2))

def percent(x):
    return float(round(x*100,4)) if x!='' else None

def controls():
    def rows(name):
        with (OLD/name).open('r',encoding='utf-8',newline='') as f:
            for r in csv.DictReader(f):
                if r['policy'] in ('Index','Mix') and r['mode']=='Keep':
                    yield r
    def key(r):
        return r.get('span',r.get('start')),r['policy'],r['cost']
    old={}
    series=defaultdict(list)
    for f in ('Months.csv','rolling/Months.csv'):
        for row in rows(f):
            series[key(row)].append(row)
    for f in ('Summary.csv','rolling/Comparison.csv'):
        for row in rows(f):
            k=key(row)
            if k[0] not in ('Early','Late','Long') and len(k[0])!=7:
                continue
            n=D(row.get('net',row.get('fresh_net')))
            path=series[k]
            require(abs(n-sum(D(x['change']) for x in path))<EPS and
                    abs(n+BASE-D(path[-1]['liquid']))<EPS and D(row['refused'])==0,
                    'control month mismatch '+str(k))
            old[k]=dict(net=n,final=BASE+n,fees=D(row['fees']),sales=int(row['closures']),
                        drawdown=None)
    for row in rows('Daily.csv'):
        k=key(row)
        require(abs(old[k]['final']-D(row['economic']))<EPS,'daily control')
        old[k]['drawdown']=D(row['drawdown'])
    require(len(old)==280,'control coverage')
    return old

def checkpoint(policy,cost,label,rows,start,end):
    times=rows[start:end]
    prev=rows[start-1]['economic'] if start else BASE
    delta=times[-1]['economic']-prev
    paid=times[-1]['paid']-(rows[start-1]['paid'] if start else ZERO)
    return dict(policy=policy,cost=cost,period=label,start=times[0]['month'],end=times[-1]['month'],
                months=len(times),opening=money(prev),economic=money(times[-1]['economic']),
                change=money(delta),average=money(delta/len(times)),paid=money(paid),
                closing_liquid=money(times[-1]['liquid']),locked=money(times[-1]['locked']),
                growth=money(times[-1]['growth']),invested=money(times[-1]['invested']),
                losses=sum(m['change']<0 for m in times),target_months=sum(m['change']>=TARGET for m in times),
                worst_month=money(min(m['change'] for m in times)),target_met=int(delta>=len(times)*TARGET))

def summarize(months,runs,resets):
    books={(r['span'],r['policy'],r['cost']):r for r in runs}
    history=defaultdict(list)
    for m in months:
        history[m['span'],m['policy'],m['cost']].append(m)
    old=controls()
    require(len(books)==len(history)==980 and len(resets)==3000,'ledger dimensions')
    # Internal controls must have the same Growth budget whenever the transfer is identical.
    for k,path in history.items():
        span,p,c=k
        if p in ('Pay','Protect'):
            for u,v in zip(path,history[span,'Split',c],strict=True):
                require(all(abs(u[col]-v[col])<EPS for col in ('growth','swept','high')),'Growth refill')
                if p=='Pay':
                    require(abs(u['economic']-history[span,'Protect',c][path.index(u)]['economic'])<EPS,
                            'idle cash withdrawal changed economic total')
        if p=='Split':
            require(abs(books[k]['net']-books[span,'Protect',c]['net']-books[k]['Core_profit'])<EPS,
                    'increment not accounted for by Core')
        require(all(m['locked']<=n['locked'] for m,n in zip(path,path[1:])),'locked decrease')
    report=dict(task='PIP-251',primary='Split',starting_usd=40000,monthly_goal_usd=4000,
                history='2020-01 to 2026-06, UTC dates, reused history',
                overlapping_scenarios=len(books),monthly_observations_including_reuse=len(months),
                distinct_dates=2373,real_trades=0,unpriced_exits=0,
                blocked_buys_across_reused_paths=sum(r['blocked'] for r in runs),
                unit='USD and percentage points, nominal after modeled expenses before tax',
                continuous={},separate_starts={},fresh_12_months={},growth_sweeps={})
    years=[]
    for cost in COSTS:
        long=report['continuous'][cost]={}
        starts=report['separate_starts'][cost]={}
        fresh=report['fresh_12_months'][cost]={}
        span_names=[m['month'] for m in history['Long','Split',cost][:67]]
        long['Cash']=dict(final=40000,net=0,drawdown_pct=0)
        for ctrl in ('Mix','Index'):
            v=old['Long',ctrl,cost]
            long[ctrl]=dict(final=money(v['final']),net=money(v['net']),fees=money(v['fees']),
                            drawdown_pct=percent(v['drawdown']),closures=v['sales'])
        for span in ('Early','Late'):
            xs=starts[span]={}
            for p in (*POLICIES,'Mix','Index'):
                r=(old if p in ('Mix','Index') else books)[span,p,cost]
                xs[p]=dict(final=money(r['final']),net=money(r['net']),
                           mean=money(r['net']/(48 if span=='Early' else 30)),
                           drawdown_pct=percent(r['drawdown']) if r['drawdown'] is not None else None)
        for p in POLICIES:
            key=('Long',p,cost)
            r=books[key]
            seq=history[key]
            high=max(seq,key=lambda x:x['change'])
            low=min(seq,key=lambda x:x['change'])
            transfers=[t for t in resets if t['span']=='Long' and t['cost']==cost and
                       t['policy']==p and t['sweep']>0]
            payments=[m['paid']-(seq[i-1]['paid'] if i else ZERO) for i,m in enumerate(seq)]
            long[p]=dict(final=money(r['final']),economic=money(r['economic']),net=money(r['net']),
                         mean=money(r['net']/78),shortfall=money(TARGET*78-r['net']),
                         locked=money(r['locked']),swept=money(seq[-1]['swept']),
                         paid=money(r['paid']),full_payments=sum(t==TARGET for t in payments),
                         positive_payments=sum(t>0 for t in payments),
                         growth_final=money(seq[-1]['growth']),core_unlocked_final=money(seq[-1]['unlocked']),
                         first_transfer=str(transfers[0]['day']) if transfers else None,
                         transfers=len(transfers),fees=money(r['fees']),buys=r['buys'],closures=r['sales'],
                         losses=sum(m['change']<0 for m in seq),
                         months_ge_4000=sum(m['change']>=TARGET for m in seq),
                         worst_month=low['month'],worst=money(low['change']),best_month=high['month'],
                         best=money(high['change']),without_best_net=money(r['net']-max(ZERO,high['change'])),
                         drawdown_pct=percent(r['drawdown']),month_dd_pct=percent(r['monthly_dd']),
                         peak=str(r['peak']),trough=str(r['trough']),
                         peak_value=money(r['from_value']),trough_value=money(r['to_value']),
                         worst_dollars=money(r['worst_dollars']),lowest_liquid=money(r['low_ex_paid']),
                         below_principal_days=r['below_initial'],growth_dd_pct=percent(r['growth_dd']),
                         first_core_lot_dd_pct=percent(r['first_lot_dd']),max_coin_pct=percent(r['peak_coins']),
                         net_by_asset={a:money(r[a+'_profit']) for a in ('SPY','BTC','ETH','Core')},
                         difference={a:money(r['net']-comparison['net']) for a,comparison in
                                     [('Keep',books['Long','Keep',cost]),('Mix',old['Long','Mix',cost]),
                                      ('Index',old['Long','Index',cost])]})
            for first,end,label in [(0,12,'first12'),(12,16,'next4'),(0,16,'first16'),
                                   (12,78,'after_first12'),(16,78,'after_first16'),
                                   (0,48,'first48'),(48,78,'next30'),
                                   *[(i,min(i+12,78),str(2020+i//12)) for i in range(0,78,12)]]:
                years.append(checkpoint(p,cost,label,seq,first,end))
            gains={name:books[name,p,cost]['net'] for name in span_names}
            carried=[sum(r['change'] for r in seq[i:i+12]) for i in range(67)]
            best=max(gains,key=gains.get)
            worst=min(gains,key=gains.get)
            fresh[p]=dict(count=67,met=[k for k,v in gains.items() if v>=12*TARGET],
                          carried_met=sum(g>=12*TARGET for g in carried),
                          lost=sum(g<0 for g in gains.values()),median_net=money(median(gains.values())),
                          best=best,best_net=money(gains[best]),worst=worst,worst_net=money(gains[worst]),
                          beat_keep=sum(v>books[k,'Keep',cost]['net'] for k,v in gains.items()),
                          beat_mix=sum(v>old[k,'Mix',cost]['net'] for k,v in gains.items()),
                          beat_spy=sum(v>old[k,'Index',cost]['net'] for k,v in gains.items()),
                          any_sweep=sum(books[k,p,cost]['locked']>0 for k in gains),
                          smaller_dd_than_keep=sum(books[k,p,cost]['drawdown']+EPS<
                                                   books[k,'Keep',cost]['drawdown'] for k in gains))
        report['growth_sweeps'][cost]=[
            dict(day=str(x['day']),transfer=money(x['sweep']),locked=money(x['locked']),
                 budget=money(x['budget']),growth_pct=percent(x['growth_share']))
            for x in resets if x['span']=='Long' and x['cost']==cost and x['policy']=='Split'
            and x['sweep']>0]
    return report,years
