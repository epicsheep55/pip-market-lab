"""Pinned private replay. Read a separately permitted local ZIP, never retrieve data."""
import json
import math
import sys
from pathlib import Path
from statistics import median
sys.path.insert(0,str(Path(__file__).resolve().parent))
from model import (HERE, STRATS, COST, HORIZONS, SCHEDULES, DATES, JAN, INIT, BILL,
                   account, choices, read_archive, exposure, grow, now, sha, dump)

def schedule_summary(rows, meta, is_fixed):
    result=meta.copy()
    if not rows:
        return result
    for name in ['saved','paid','end','profit','consecutive','low']:
        result['median_'+name]=median(r[name] for r in rows)
    for name in ['capacity','spend_capacity']:
        result[name]=median(r[name] for r in rows)
    flags=['full','retained','joint','below','floor','all_floor','unimpaired','zero','floor_impossible','indexed_full','indexed_retained']
    if is_fixed:
        flags.extend(['best_year_full','best_year_retained','best_year_joint'])
        result['median_best_year_saved']=median(r['best_year_saved'] for r in rows)
    for name in flags:
        result[name]=sum(r[name] for r in rows)
    eaten=[r['saved']-r['end'] for r in rows if r['full'] and not r['retained']]
    result['spent_savings']=len(eaten)
    result['median_spent_if_depleted']=median(eaten) if eaten else None
    result['min_capacity']=min(r['capacity'] for r in rows)
    result['max_capacity']=max(r['capacity'] for r in rows)
    result['min_paid']=min(r['paid'] for r in rows)
    result['max_paid']=max(r['paid'] for r in rows)
    result['worst_low']=min(r['low'] for r in rows)
    return result

def schedules(data):
    result={}
    disjoint={}
    for wait,h in SCHEDULES:
        length=wait+h
        for era in ['all','later']:
            starts,meta=choices(data,length,era)
            if meta['first_possible'] is None:
                continue
            for name in STRATS:
                for cost in COST:
                    rows=[]
                    key=f'{wait}/{h}/{era}/{name}/{cost}'
                    for y in starts:
                        gross=exposure(data[JAN[y]:JAN[y]+length],name)
                        a=account(gross,cost,wait,name!='drift')
                        rows.append(a)
                        if era=='all' and (y-1964)%(length//12)==0:
                            disjoint[f'{key}/{y}']={k:a[k] for k in ['saved','paid','profit','end','low','joint','capacity']}
                    result[key]=schedule_summary(rows,meta,name!='drift')
    return result,disjoint

def holding(data):
    summary={}
    for length in HORIZONS:
        for era in ['all','later']:
            years,meta=choices(data,length,era)
            if not years:
                summary[f'{length}/{era}']=meta
                continue
            data_blocks=[data[JAN[y]:JAN[y]+length] for y in years]
            returns={n:[exposure(rows,n) for rows in data_blocks] for n in STRATS}
            paths={(n,c):[grow(path,c) for path in returns[n]] for n in STRATS for c in COST}
            last={(n,c):[p[-1] for p,_ in paths[n,c]] for n in STRATS for c in COST}
            for cost in COST:
                for name in STRATS:
                    values=last[name,cost]
                    downs=[dd for _,dd in paths[name,cost]]
                    win=lambda a,b: sum(x>y for x,y in zip(a,b,strict=True))
                    own=summary[f'{length}/{era}/{name}/{cost}']=dict(
                        **meta,median=median(values),minimum=min(values),maximum=max(values),
                        first_min_launch=years[values.index(min(values))],
                        first_max_launch=years[values.index(max(values))],
                        target_hits=sum(w>=INIT+BILL*length for w in values),losses=sum(w<INIT for w in values),
                        median_dd=median(downs),worst_dd=max(downs),worst_first_launch=years[downs.index(max(downs))],
                        ahead={n:win(values,last[n,cost]) for n in STRATS if n!=name})
                    if name=='value':
                        own['ahead_base']={n:win(values,last[n,'base']) for n in STRATS if n!=name}
                    if length==180 and name=='value':
                        interactions=[math.log(v/w)-math.log(g/l) for v,w,g,l in zip(
                            values,last['weak',cost],last['growth',cost],last['cheapGrowthWeak',cost],strict=True)]
                        own.update(median_interaction=median(interactions),positive=sum(x>0 for x in interactions))
                        by_size={}
                        for group, offset in [('small',0),('big',16)]:
                            val=[grow([r[offset+15] for r in block],cost)[0][-1] for block in data_blocks]
                            exp=[grow([r[offset+3] for r in block],cost)[0][-1] for block in data_blocks]
                            by_size[group]=dict(ahead=win(val,exp),median_ratio=median(v/g for v,g in zip(val,exp,strict=True)))
                        own['within_size']=by_size
    return summary

def matched(data):
    start=JAN[2016]
    block=data[start:]
    if None in block or len(block)!=130:
        return dict(withheld=True)
    out={}
    for name in STRATS:
        gross=exposure(block,name)
        for cost in COST:
            series,draw=grow(gross,cost)
            changes=[x-y for x,y in zip(series,[INIT]+series[:-1],strict=True)]
            def slice_result(a,b):
                movements=changes[a:b]
                return dict(first=DATES[start+a],last=DATES[start+b-1], months=b-a,
                    end=series[b-1], change=sum(movements),average=sum(movements)/(b-a),
                    hits=sum(x>=BILL for x in movements),losses=sum(x<0 for x in movements),
                    worst=min(movements),worst_month=DATES[start+a+movements.index(min(movements))])
            out[f'{name}/{cost}']=dict(
                year_1=slice_result(0,12),month_16=slice_result(0,16),to_june=slice_result(0,126),
                after_year_1=slice_result(12,126),extension=slice_result(126,130),
                full=slice_result(0,130),full_drawdown=draw,
                year_segments=[slice_result(a,min(a+12,126)) for a in range(0,126,12)])
    return out

def decision(hold,spend):
    comparison={}
    for era in ['all','later']:
        for c in COST:
            target=hold[f'180/{era}/value/{c}']
            schedule=spend[f'180/120/{era}/value/{c}']
            if not target['n'] or not schedule['n']:
                return dict(withheld=True)
            controls=['growth','weak','mix']
            checks={}
            for other in controls:
                alt=hold[f'180/{era}/{other}/{c}']
                alt_low=hold[f'180/{era}/{other}/base']
                rival=spend[f'180/120/{era}/{other}/{c}']
                checks[other]=dict(equal_costs=target['median']>alt['median'] and target['ahead'][other]>target['n']/2,
                    rival_at_base=target['median']>alt_low['median'] and target['ahead_base'][other]>target['n']/2,
                    more_joint=schedule['joint']>rival['joint'])
            comparison[f'{era}/{c}']=dict(checks=checks,
                complement=target['positive']>target['n']/2 and target['median_interaction']>0,
                typical=2*schedule['joint']>=schedule['n'],dependable=schedule['floor']==schedule['n'])
    return comparison

def main(path,write=False):
    for filename in ['Protocol.json','Code.json']:
        for f,val in json.loads((HERE/filename).read_bytes())['files'].items():
            if sha(HERE/f)!=val:
                raise ValueError('Source changed '+f)
    data,coverage=read_archive(path)
    holds=holding(data)
    spending,disjoint=schedules(data)
    results={'Coverage.json':coverage,'Holding.json':holds,'Spending.json':spending,
             'Disjoint.json':disjoint,'Matched.json':matched(data),'Decision.json':decision(holds,spending)}
    for name,object_ in results.items():
        if write:
            dump(name,object_)
        elif object_!=json.loads((HERE/name).read_bytes()):
            raise ArithmeticError('Replay mismatch '+name)
    if write:
        dump('Evidence.json',dict(utc=now(),python=sys.version,files={f:sha(HERE/f) for f in [*results,'Code.json']}))
    print('Verified aggregate calculations',len(holds),len(spending),len(disjoint))

if __name__=='__main__':
    main(sys.argv[1],sys.argv[2:]==['--write'])
