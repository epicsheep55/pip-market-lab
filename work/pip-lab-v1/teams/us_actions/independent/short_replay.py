"""Exact short-window calculations from accepted public records. No lead results imported."""
from pathlib import Path
from datetime import date
from fractions import Fraction as F
from collections import Counter
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from diagnostics import audit_keys,inspect,final,rows_csv,LOC
from market_source import safe,check,digest,obj,encode,runtime,write_or_check
from basis import Row,BASE,SYMBOLS,COLUMNS,ALLOCATION,fmt,window,asdate
from action_checks import DAYS,ENDS,quarter,SERIES_END,ratios,refs_check
from sessions import require_complete
LOCK={'ShortPlan.md':'87689a92872dff6476e2ea4f3770089fe5e579e7c2600a99345519db60ce8269',
      '../recent/Plan.md':'422f537e2542535ff12fbb0821d10654ab8b7bed6c52c5a344e744a0a8d5609e',
      'CoverageMatch.json':'81e0460b8a1312abd8abf39ff8b3eae393e908a2426990464a5633a5a7661fdf',
      'diagnostics.py':'704d709fa4057d4dd3b1bb08185889d1f1b8721ff941fa964f369b6234e8ad5c'}
FIELDS={
 'Ledger':','.join(COLUMNS),
 'Monthly':'path,capital,bp,day,full_month,proceeds,receivable,economic_value,change',
 'LocalInputs':'day,symbol,close,split,dividend,pay',
 'Marks':'path,capital,bp,day,modeled_proceeds,claim,economic_value,peak,drawdown_dollars,drawdown_fraction',
 'Components':'path,capital,bp,symbol,allocation,units,entry_value,entry_cost,exit_value,exit_cost,gross_claim,net_including_claim'}
def data():
    for s,h in LOCK.items():check(digest(safe((HERE/s).resolve()))==h,'pin '+s)
    rec,tables=audit_keys()
    final(rec)
    report,problems,holds,_=inspect(rec,tables)
    p=tables['prices']
    splits=tables['splits']
    div=tables['dividends']
    complete=[d for d in DAYS if all((d,s) in p and p[d,s][0]>0 for s in SYMBOLS)]
    end=max(complete)
    earliest=end
    while LOC[earliest]>0 and DAYS[LOC[earliest]-1] in complete:
        earliest=DAYS[LOC[earliest]-1]
    begin=min(x for x in ENDS if earliest<=x<=end)
    dates=sorted(d for d in complete if begin<=d<=end)
    require_complete(dates,begin,end)
    check((earliest,begin,end)==(date(2026,5,15),date(2026,5,29),date(2026,12,24)),'calendar choice')
    check(not(set(dates)&set(problems)) and not any(begin<d<=end for d,s in holds),'observed and resolved')
    check(not any(begin<=d<=end for d,s in splits),'no split')
    events={(d,s):v[0] for (d,s),v in div.items() if begin<d<=end}
    need=Counter((s,2026,q) for s in SYMBOLS for q in (2,3,4))
    check(Counter((s,*quarter(d)) for d,s in events)==need and min(events.values())>0,'claim calendar')
    _,series=refs_check(p)
    confirmed=[]
    for k in sorted(events):
        if k[0]>SERIES_END:continue
        factor,amount,a,h,t=ratios(k,p,splits,div,series)
        check(factor==1 and amount==events[k] and max(abs(a-t),abs(h-t))<F(1,10000),'June check')
        confirmed.append((str(k[0]),k[1]))
    check(len(confirmed)==3 and len(events)==9,'claim sources')
    rows={d:{s:Row(d,s,p[d,s][0],1,events.get((d,s),0),None) for s in SYMBOLS} for d in dates}
    return dates,rows,confirmed
def cash(s):return F(s)*BASE
def cost(value,bp):
    if value==0:return 0
    fee,r=divmod(value*bp,10000)
    check(r==0,'exact costs')
    return BASE+fee
def run():
    ds,tape,confirmed=data()
    start,end=ds[0],ds[-1]
    months=sorted(set(ENDS)&set(ds)-{start})
    check(len(months)==6 and months[-1]==date(2026,11,30),'six full')
    groups={k:[] for k in FIELDS}
    rows=groups['LocalInputs']
    for d in ds:
        for s in SYMBOLS:
            r=tape[d][s]
            rows.append([d,s,fmt(r.px),r.factor,fmt(r.dividend),''])
    details={}
    for cap in (40000,8):
        for bp in (5,20):
            for path,weights in ALLOCATION.items():
                key=[path,cap,bp]
                checks={d:window(tape,ds[:ds.index(d)+1],set(months),cap,path,bp,'recent')for d in [*months,end]}
                row=checks[end]
                groups['Ledger'].append([row[f]for f in COLUMNS])
                principal=cap*BASE
                alloc={s:principal*w//10 for s,w in zip(SYMBOLS,weights,strict=True)}
                qty={}
                first={}
                entry_fee={}
                for s in SYMBOLS:
                    px=tape[start][s].px
                    q=0
                    while (q+1)*px+cost((q+1)*px,bp)<=alloc[s]:q+=1
                    qty[s]=q
                    first[s]=q*px
                    entry_fee[s]=cost(q*px,bp)
                    check(q==row[s.lower()] and first[s]+entry_fee[s]<=alloc[s],s+' whole shares')
                idle=principal-sum(first.values())-sum(entry_fee.values())
                check(cash(row['initial_cash'])==idle>=0,'opening cash')
                net=previous=peak=principal
                high=start
                dd=0
                peak_date=low_date=start
                maxdd_pct=F(0)
                full_claims={s:0 for s in SYMBOLS}
                later_claims=0
                later_full=0
                top_weights={s:F(0) for s in SYMBOLS}
                movements=[]
                for d in ds:
                    last={s:qty[s]*tape[d][s].px for s in SYMBOLS}
                    fee={s:cost(x,bp)for s,x in last.items()}
                    for s in SYMBOLS:
                        claim=tape[d][s].dividend*qty[s]
                        full_claims[s]+=claim
                        if d>SERIES_END:later_claims+=claim
                    paid=0
                    sale=sum(last.values())-sum(fee.values())
                    funds=idle+sale
                    accrued=sum(full_claims.values())
                    net=funds+accrued
                    gross=idle+sum(last.values())
                    for s in SYMBOLS:
                        top_weights[s]=max(top_weights[s],F(last[s],gross))
                    check(net-principal==sum(qty[s]*(tape[d][s].px-tape[start][s].px)-fee[s]-entry_fee[s]+full_claims[s]for s in SYMBOLS),'direct identity')
                    if net>peak:peak=net;high=d
                    fall=peak-net
                    if fall>dd:dd=fall;peak_date=high;low_date=d
                    maxdd_pct=max(maxdd_pct,F(fall,peak))
                    groups['Marks'].append([*key,d,*map(fmt,(funds,accrued,net,peak,fall)),str(F(fall,peak))])
                    if d in checks:
                        w=checks[d]
                        for field,value in [('proceeds',funds),('unpaid',accrued),('sale',sale),('end_value',net),('drawdown',dd),('paid',paid)]:
                            check(cash(w[field])==value,'closed form '+field)
                        change=net-previous
                        movements.append(change)
                        groups['Monthly'].append([*key,d,int(d in months),*map(fmt,(funds,accrued,net,change))])
                        previous=net
                        if d==months[-1]:later_full=later_claims
                check(sum(movements)==net-principal==cash(row['net']),'movements')
                full=movements[:-1]
                check(row['hits']==sum(x>=4000*BASE for x in full)and row['loss_months']==sum(x<0 for x in full)and cash(row['worst_month'])==min(full),'full metrics')
                for s in SYMBOLS:
                    contribution=last[s]-first[s]-entry_fee[s]-fee[s]+full_claims[s]
                    groups['Components'].append([*key,s,fmt(alloc[s]),qty[s],*map(fmt,(first[s],entry_fee[s],last[s],fee[s],full_claims[s],contribution))])
                details['_'.join(map(str,key))]=dict(sales=sum(x>0 for x in qty.values()),entry_fees=fmt(sum(entry_fee.values())),
                    exit_fees=fmt(sum(fee.values())),net_full=fmt(sum(full)),profit_vs_goal=fmt(sum(full)-24000*BASE) if cap==40000 else None,
                    full_single_source_claims=fmt(later_full),net_partial=fmt(movements[-1]),net_including_claims=fmt(net-principal),
                    sale_plus_residual_profit=fmt(funds-principal),claims=fmt(accrued),claims_single_source=fmt(later_claims),
                    claims_on_checked_dates=fmt(accrued-later_claims),largest_dollar_fall=fmt(dd),fall_high_date=str(peak_date),fall_low_date=str(low_date),
                    maximum_decline_pct=f'{float(maxdd_pct*100):.6f}',ending_gross_weights_pct={s:f'{float(F(last[s]*100,gross)):.6f}'for s in SYMBOLS},
                    max_gross_weights_pct={s:f'{float(x*100):.6f}'for s,x in top_weights.items()},positive_full_months=sum(x>0 for x in full))
    check(len(groups['Ledger'])==16 and len(groups['Monthly'])==112 and len(groups['Marks'])==len(ds)*16 and len(groups['Components'])==48,'outputs')
    report=dict(method=digest(safe(Path(__file__))),pins=LOCK,raw_sessions=len(ds),price_references=len(ds)*3,
                full_months=list(map(str,months)),partial_end=str(end),start=str(start),
                june_distributions_checked=confirmed,all_unknown_payment_dates=9,events_without_adjusted_comparison=6,
                accounts=details,rows={k:len(v)for k,v in groups.items()},cash_control_net=0,real_orders=0,
                annual_estimate=None,payout=None)
    return report,{k:rows_csv(FIELDS[k],v)for k,v in groups.items()}
def main():
    runtime()
    report,items=run()
    report['outputs']={k:write_or_check('Short'+k+'.csv',b)for k,b in items.items()}
    print(write_or_check('ShortReview.json',encode(report)))
if __name__=='__main__':main()
