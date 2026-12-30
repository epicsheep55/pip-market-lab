"""PIP-168 retrospective audit. No imports of the lead code or calculated signals."""
import csv
import json
import sys
from collections import Counter
from datetime import date, timedelta
from fractions import Fraction as Q
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from fixtures import CAPITAL, COSTS, PRINCIPAL, LAB, digest, ledger
assert sys.version_info[:2]==(3,12) and __debug__


def rows(name):
    with (LAB/name).open(encoding='utf-8',newline='') as f:
        return list(csv.DictReader(f))


def read(name):
    return json.loads((LAB/name).read_text(encoding='utf-8'))


def compare(data, **fields):
    for key,value in fields.items():
        actual=data[key]
        assert str(actual)==str(value), (key,actual,value,data)


def select(data,case,rule,delay):
    return [r for r in data if (r['case'],r['rule'],r['delay'])==(case,rule,str(delay))]


for receipt in ['Freeze.json','Methods.json']:
    for name,expected in read(receipt)['sha256'].items():
        assert digest(LAB/name)==expected

source=rows('../vibe_cross/Prices.csv')
dates=[b['date'] for b in source]
assert len(source)==1126
assert dates==[str(date(2023,11,1)+timedelta(days=i)) for i in range(1126)]
op,hi,lo,cl=[[Q(b[k]) for b in source] for k in ['open','high','low','close']]
assert all(0<l<=min(o,c)<=max(o,c)<=h for o,h,l,c in zip(op,hi,lo,cl))
index=range(61,len(dates))
avg={i:sum(cl[i-20:i])/20-sum(cl[i-50:i])/50 for i in range(60,len(dates))}
up=[i for i in index if avg[i]>0>=avg[i-1]]
down=[i for i in index if avg[i]<0<=avg[i-1]]
assert (len(up),len(down))==(12,13)

fees={'standard':6200,'stress':12400}
ratios={'half':Q(1,2),'three_quarters':Q(3,4)}
names={2024:'development',2025:'validation',2026:'later'}
prior=rows('../replication20/common_clock/Trades.csv')
all_days,all_sales,all_pairs,all_years=[rows(n+'.csv') for n in ['Daily','Trades','Paired','Periods']]
summary=read('Summary.json')
assert summary['cash_ending']==CAPITAL and summary['missing_days']==0
assert [len(r) for r in (all_days,all_sales,all_pairs,all_years)]==[12780,122,96,36]


def schedule(case,rule,delay):
    # Search each possible holding interval for its first exit event using independent
    # date and priority ordering. These intervals need no blocked up-cross in this sample.
    trades=[]
    for entry in ([61] if rule=='hold' else up):
        assert not trades or trades[-1]['exit']<entry
        stop=op[entry]*Q(17,20)
        events=[(index[-1],4,cl[-1],'end','close')]
        if rule!='hold':
            events.extend((i,1,op[i],'cross','open') for i in down if i>entry)
            events.extend((i,0,op[i],'gap' if op[i]<stop else 'stop','open')
                          for i in range(entry+1,len(dates)) if op[i]<=stop)
            events.extend((i,3,stop,'stop','day') for i in range(entry,len(dates)) if lo[i]<=stop)
        natural_exit=min(events)[0]
        marked={i:ledger(op[entry],cl[i],case)['net'] for i in range(entry,natural_exit)}
        arm=request=None
        if rule in ratios:
            arm=next((i for i in marked if marked[i]>=62000),None)
            if arm is not None:
                request=next((i for i in marked if i>=arm and
                              marked[i]<=ratios[rule]*max(marked[j] for j in range(entry,i+1))),None)
                if request is not None and request+delay<len(dates):
                    events.append((request+delay,2,op[request+delay],'protect','open'))
        end,_,px,reason,phase=min(events)
        gains={i:marked[i] for i in range(entry,end)}
        if arm is not None:
            assert arm<end
        if request is not None:
            assert request<end
        trades.append(dict(entry=entry,exit=end,px=px,reason=reason,phase=phase,
                           arm=arm,request=request,gains=gains,**ledger(op[entry],px,case)))
    return trades


def verify(case,rule,delay):
    key=rule+('_delayed' if delay==2 else '')
    s=summary['costs'][case][key]
    trades=schedule(case,rule,delay)
    sales=select(all_sales,case,rule,delay)
    daily=select(all_days,case,rule,delay)
    pairs=select(all_pairs,case,rule,delay)
    years=select(all_years,case,rule,delay)
    base=[r for r in prior if r['case']==case and r['rule']==('hold' if rule=='hold' else 'sma')]
    reserve=PRINCIPAL+fees[case]
    balance=CAPITAL
    diffs=[]
    for r,t,b in zip(sales,trades,base,strict=True):
        start,end=t['entry'],t['exit']
        peak=max(t['gains'], key=t['gains'].get)
        req=t['request']
        assert dates[start]==b['entry_date']
        assert reserve<=min(820000,balance//10)
        assert Q(r['exit_price'])==t['px'] and Q(r['entry_price'])==op[start]
        compare(r,entry_date=dates[start],exit_date=dates[end],reason=t['reason'],
                balance_before=balance, balance_after=balance+t['net'],exposed_days=end-start+1,
                exit_phase=t['phase'],arm_date=dates[t['arm']] if t['arm'] else '',
                trigger_date=dates[req] if req else '',trigger_net=t['gains'][req] if req else '',
                trigger_peak=max(t['gains'][j] for j in range(start,req+1)) if req else '',
                best_date=dates[peak],best_close_net=t['gains'][peak],
                permitted=min(820000,balance//10),reserved=reserve,
                below_min_buy=1,below_min_sale=int(t['gross_sale']<5000000),
                **{k:t[k] for k in ('net','cost','gross_sale','after_rate','fixed_both')})
        if rule in ratios:
            diff=t['net']-int(b['net'])
            pair=pairs[len(diffs)]
            compare(pair,entry_date=dates[start],base_exit=b['exit_date'],candidate_exit=dates[end],
                    base_net=b['net'],candidate_net=t['net'],change=diff,reason=t['reason'],
                    days_saved=dates.index(b['exit_date'])-end)
            diffs.append(diff)
        else:
            compare(b,exit_date=dates[end],net=t['net'],cost=t['cost'])
        balance+=t['net']
    net=balance-CAPITAL
    costs=sum(t['cost'] for t in trades)
    win=max([0]+[t['net'] for t in trades])
    compare(s,net=net,cost=costs,ending=balance,entries=len(trades),closed=len(trades),
            without_best=net-win,largest_gain=win,open_final=0,missing_entries=0,missing_exits=0,
            below_min_buy=len(trades),below_min_sale=len(trades),blocked=0,denied=0,
            closed_proceeds_net_of_both_costs=net+len(trades)*PRINCIPAL,
            exposed=sum(t['exit']-t['entry']+1 for t in trades),
            held_at_close=sum(len(t['gains']) for t in trades))
    assert s['exit_counts']==dict(Counter(t['reason'] for t in trades))
    equity={60:CAPITAL}
    settled={60:CAPITAL}
    peak_balance=CAPITAL
    dd=Q(0)
    for i,r in zip(index,daily,strict=True):
        active=[t for t in trades if t['entry']<=i<=t['exit']]
        assert len(active)<=1
        current=active[0] if active else {}
        opening=current.get('entry')==i
        closing=current.get('exit')==i
        hold=i in current.get('gains',{})
        mark=current['gains'][i] if hold else ''
        best=max(current['gains'][j] for j in range(current['entry'],i+1)) if hold else ''
        equity[i]=CAPITAL+sum(t['net'] for t in trades if t['exit']<=i)+(mark or 0)
        settled[i]=equity[i]-(mark or 0)
        peak_balance=max(peak_balance,equity[i])
        dd=min(dd,Q(equity[i]-peak_balance,peak_balance))
        signal='flat' if rule=='hold' else ('up' if i in up else 'down' if i in down else 'flat')
        compare(r,date=dates[i],signal=signal,entry=int(opening),held_at_close=int(hold),
                exit=current['reason'] if closing else 'none',exposed=int(bool(active)),
                equity=equity[i],settled=settled[i],free_cash=settled[i]-reserve*hold,
                reserved=reserve*hold,close_net=mark,best_close_net=best,blocked=0,denied=0,
                request_at_close=int(current.get('request')==i),
                pending_at_open=int(bool(current.get('request')) and i>current['request']))
    assert s['max_drawdown_pct']==round(float(dd*100),8)
    spans={}
    count={}
    for (year,label),r in zip(names.items(),years,strict=True):
        days=[i for i in index if dates[i].startswith(str(year))]
        start,end=days[0]-1,days[-1]
        closed=[t for t in trades if t['exit'] in days]
        spans[label]=equity[end]-equity[start]
        count[label]=len(closed)
        compare(r,period=label,year=year,sales=count[label],start=dates[start+1],end=dates[end],
                entries=sum(t['entry'] in days for t in trades),
                cost=sum(t['cost'] for t in closed),settled_change=sum(t['net'] for t in closed),
                value_change=spans[label],end_unrealized=equity[end]-settled[end],ending_equity=equity[end])
    assert spans==s['value_change'] and sum(spans.values())==net
    out=dict(case=case,rule=rule,delay=delay,net=net,without_best=net-win,
             value_changes=spans,sales=count)
    if rule in ratios:
        a,h=summary['costs'][case]['sma'],summary['costs'][case]['hold']
        total=sum(diffs)
        without=total-max([0]+diffs)
        compare(s['paired'],incremental_net=total,improvement_without_best=without,
                improved=sum(v>0 for v in diffs),worsened=sum(v<0 for v in diffs),
                identical=diffs.count(0),matched=len(diffs),unmatched=[])
        assert total==net-a['net']
        gates={'full':net>max(0,a['net'],h['net']),'above_cash_and_hold_without_best':net-win>max(0,h['net']),
               'advantage_without_best_change':without>0,'complete':True,'minimum_verified':False,
               'varied_markets':False,'unseen':False}
        for period in ['validation','later']:
            gates[period]=spans[period]>max(0,a['value_change'][period],h['value_change'][period])
            gates[period+'_100_sales']=count[period]>=100
        assert s['tests']==gates and not any([s['passed'],all(gates.values())])
        out.update(failed=[k for k,v in gates.items() if not v],paired_net=total,
                   paired_without_best=without,paired_without_worst=total-min([0]+diffs),
                   worst_pair_entry=dates[trades[diffs.index(min(diffs))]['entry']])
    return out


def show_repricing(rule):
    # Explanatory only. Standard sales are kept fixed for an accounting bridge.
    original=schedule('standard',rule,1)
    stressed=schedule('stress',rule,1)
    original_net=sum(t['net'] for t in original)
    new_net=sum(t['net'] for t in stressed)
    fixed=sum(ledger(op[t['entry']],t['px'],'stress')['net'] for t in original)
    changed=[dates[a['entry']] for a,b in zip(original,stressed,strict=True) if a['exit']!=b['exit']]
    return dict(standard=original_net,stress_on_standard_dates=fixed,actual_stress=new_net,
                cost_effect=fixed-original_net,decision_effect=new_net-fixed,
                changed_exit_entry_dates=changed)


audit=[verify(case,rule,delay) for case in COSTS for rule in ('sma','hold','half','three_quarters')
       for delay in ([1,2] if rule in ratios else [1])]
out=dict(units='integer microdollars',daily=len(all_days),sales=len(all_sales),
         annual=len(all_years),pairs=len(all_pairs),prices=len(source),up=len(up),down=len(down),
         records=audit,post_hoc_diagnostics=['paired_without_worst','fee_attribution'],
         fee_attribution={r:show_repricing(r) for r in ratios},
         sha256={s:digest(LAB/s) for s in ['critic/reconcile.py','critic/fixtures.py','critic/Adverse.json',
                 'Freeze.json','Methods.json','Daily.csv','Trades.csv','Periods.csv','Paired.csv','Summary.json']})
target=HERE/'Audit.json'
blob=json.dumps(out,indent=2)+'\n'
if target.exists():
    assert target.read_text(encoding='utf-8')==blob
else:
    target.write_text(blob,encoding='utf-8',newline='\n')
print(out['fee_attribution'])
for row in audit:
    if row['delay']==1 and row['rule'] in ratios:
        print(row)
