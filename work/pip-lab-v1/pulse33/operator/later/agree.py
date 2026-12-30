"""Reconcile independent decision dates, account arithmetic and SPY before publication."""
from pathlib import Path
from decimal import Decimal
import json,sys,runpy
HERE=Path(__file__).resolve().parent
PULSE=HERE.parents[1]
base=runpy.run_path(str(HERE/'monthly.py'))
need,file=base['need'],base['file']
def read(p):return json.loads(p.read_bytes())
def verify():
    base['check_sources']()
    panel=base['load']()
    targets,timing=base['plan'](panel)
    need(read(HERE/'targets.json')==targets==read(PULSE/'dataset/later/Targets.json'))
    results=read(HERE/'Monthly.json')
    calc=base['simulate'](panel,targets,timing)
    calc['checks']=base['controls'](panel)
    need(results==calc)
    other=read(PULSE/'costs/later/Independent.json')
    need(other['orders']==other['accepted_sales']==0 and other['price_sessions']==357)
    need(set(other['accounts'])==set(results['accounts'])==set(base['RULES']))
    count=0
    diff=Decimal(0)
    def check(a,b,fields):
        nonlocal count,diff
        for x,y in fields.items():
            delta=abs(Decimal(str(a[x]))-Decimal(str(b[y])))
            need(delta<Decimal('1e-7'),x+' differs from '+y)
            diff=max(delta,diff)
            count+=1
    for k,group in results['accounts'].items():
        need(set(group)==set(other['accounts'][k])=={'5','20'})
        for level,row in group.items():
            ref=other['accounts'][k][level]
            need(row['goal']==ref['reached_56000'] and ref['status']=='scored')
            check(row,ref,dict(final='final',total_change='gain',avg='average',fees='fees',drawdown='drawdown',
                               months_at_goal='months_above_or_equal_4000',declines='losing_months',
                               purchases='buys',sales='sales',closed='closures',without_best='gain_without_strongest'))
            for item,refrow in zip(row['months'],ref['months'],strict=True):
                check(item,refrow,dict(closing='closing',fees='fees',buys='buys',sales='sales',closures='closures',
                                       turnover='turnover',net='gain',drawdown='running_drawdown'))
                for f,g in [('month','month'),('first','first_close'),('last','last_close')]:
                    need(item[f]==refrow[g])
                if item['buys']:need(item['purchase_session']==refrow['buy_close'])
    raw=read(HERE/'TimeMachine.json')
    independent=read(PULSE/'routing/later/Observed.json')
    need(raw['eligible_sales']==raw['orders']==0 and raw['future_changes_preserve_input'])
    for a,b in [('date','date'),('entry_bar','slot'),('entry','entry'),('stop','stop'),('target','target')]:
        need(raw['plan'][a]==independent['selection'][b])
    mc=raw['mc']
    need(mc['replays']==10000 and mc['seed']==19 and mc['window']==2 and mc['pool_sessions']==independent['selection']['prior_full'])
    r=independent['simulated_10000']
    for a,b in [('target','target'),('stop','stop'),('neither','close'),('green','green')]:
        need(Decimal(str(mc['p_'+a]))*10000==r[b])
    for field in ['median_close','p5_close','p95_close','avg_R']:need(mc[field]==r[field])
    for field in ['triggered','target','stop','close','avg_R','green']:
        need(raw['history'][field]==independent['history']['skill'][field]==independent['history']['strict_1550'][field])
    p=raw['later_unseen_at_signal']
    need(p['outcome']==independent['later']['outcome'] and p['bars_checked']==independent['later']['expected_bars'])
    need(p['bar']==76 and independent['later']['first_bar_start_et']=='15:50')
    for a,b in [('low','first_bar_low'),('high','first_bar_high'),('close','cutoff_close')]:
        need(p[a]==float(independent['later'][b]))
    measured=results['accounts']
    return dict(orders=0,qualifying_paper_trades=0,commission_assumptions=2,month_results=64,
                verified_monthly_targets=32,comparisons=count,max_numeric_difference=str(diff),
                intraday=dict(simulated=10000,signal_count=raw['history']['triggered'],later=p['outcome']),
                best_at_5=max(measured,key=lambda k:measured[k]['5']['final']),
                best_at_20=max(measured,key=lambda k:measured[k]['20']['final']),
                reached_average=sum(int(x['goal']) for group in measured.values() for x in group.values()),
                positive_without_best=[(k,b)for k in measured for b in ('5','20') if measured[k][b]['without_best']>0])
if __name__=='__main__':
    need(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site)
    status=verify()
    print(file('Agreement.json',status,sys.argv[1]))
    print(status)
