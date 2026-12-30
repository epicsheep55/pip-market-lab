"""Standalone descriptive sample only. Reads saved data; no network path is invoked."""
from pathlib import Path
import sys, csv, io
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE.parent/'discrete'))
import audit as source
import ledger as L
from ledger import D, guard, sha, SYMS, PATHS
from audit import as_csv, as_json, day, get, write, DATES, ENDS
def persist(name,b):
    p=BASE/name
    guard(p.parent==BASE and p==p.resolve(),'output')
    if not p.exists():write(p,b)
    guard(get(p)==b,'changed '+name)
    return sha(b)
def verify_sample():
    pins={BASE/'Plan.md':'422f537e2542535ff12fbb0821d10654ab8b7bed6c52c5a344e744a0a8d5609e',
          source.BASE/'RequestLog.json':'3304a9b0617b83166f5ef3d20a01a170b38b963e67a1ab3a4fa32932685bfaa7',
          source.BASE/'Coverage.json':'71dbf204af9b87188412126a99bdc677ca58b2082248268cd63203c8fb8d2c06',
          source.BASE/'audit.py':'46aa2be02ebbe1022129896b71748f93ce7ceb0f0008a55f4a1b8c60c3abfeaf'}
    for p,h in pins.items():guard(sha(get(p))==h,'frozen inputs')
    prices,common,issues,dividends,splits,summary=source.audit(final=True)
    last=DATES.index(common[-1])
    left=last
    while left>0 and DATES[left-1]in common:left-=1
    seq=DATES[left:last+1]
    guard(seq[0]==day('2026-05-15') and len(seq)==155,'final sequence')
    periods=[d for d in ENDS if d in seq]
    span=seq[seq.index(periods[0]):]
    guard(span[0]==day('2026-05-29') and span[-1]==day('2026-12-24') and len(periods)==7,'period')
    guard(all(b<=span[0] or a>span[-1] for sym,a,b,*_ in issues),'action issue')
    guard(not any(span[0]<d<=span[-1] for d,s in splits),'split')
    guard(all((d,s)in prices for d in span for s in SYMS),'complete')
    for s in SYMS:
        ex=[d for d,ss in dividends if d in span and s==ss]
        guard(len(ex)==3 and sorted(source.quarter(d)for d in ex)==[(2026,2),(2026,3),(2026,4)],'claims')
    rows=[('day','symbol','close','split','dividend','pay')]
    for d in span:
        for s in SYMS:
            rows.append((d,s,prices[d,s],1,dividends.get((d,s),0),''))
    tape=as_csv(rows)
    days,quotes=L.records(tape,span[0],span[-1])
    guard(days==span and [days[i] for i in L.endpoints(days)]==periods,'calendar')
    return days,quotes,tape
def examine(days,quotes):
    annual=[]
    for start,end in zip(ENDS,ENDS[12:]):
        portion=DATES[DATES.index(start):DATES.index(end)+1]
        annual.append((start,end,len(portion)))
    guard(len(annual)==132,'annual starts')
    monthly=[('path','capital','bp','day','full_month','proceeds','receivable','economic_value','change')]
    legs=[('path','capital','bp','symbol','allocation','units','entry_value','entry_cost','exit_value','exit_cost','gross_claim','net_including_claim')]
    daily=[('path','capital','bp','day','modeled_proceeds','claim','economic_value','peak','drawdown_dollars','drawdown_fraction')]
    rules=[]
    panels=[]
    ends=set(L.endpoints(days))
    for path in PATHS:
        for capital in (40000,8):
            for bp in (5,20):
                r=D(bp)/10000
                marks=[]
                result=L.simulate(days,quotes,ends,0,len(days)-1,path,capital,bp,'recent',marks)
                rules.append(result)
                peak=baseline=D(capital)
                draw=peakfall=totalcharge=gross=claims=total_sale=invested=D(0)
                largest_date=days[0]
                full_change=[]
                for i,(d,qty,paid,unpaid,proceeds,value) in enumerate(marks):
                    guard(paid==0 and value==proceeds+unpaid,'claim separation')
                    peak=max(peak,value)
                    draw=max(draw,peak-value)
                    if peakfall<(peak-value)/peak:
                        peakfall=(peak-value)/peak
                        largest_date=d
                    daily.append((path,capital,bp,d,proceeds,unpaid,value,peak,peak-value,peak and (peak-value)/peak))
                    if i>0 and (i in ends or i==len(days)-1):
                        delta=value-baseline
                        monthly.append((path,capital,bp,d,int(i in ends),proceeds,unpaid,value,delta))
                        if i in ends:full_change.append(delta)
                        else:partial=delta
                        baseline=value
                guard(len(full_change)==6 and sum(full_change)+partial==result['net'] and result['net']==value-capital,'changes')
                guard(result['hits']==sum(v>=4000 for v in full_change) and result['loss_months']==sum(v<0 for v in full_change),'monthly counts')
                guard(result['drawdown']==draw and result['worst_month']==min(full_change),'risk')
                for i,s in enumerate(SYMS):
                    q=qty[i]
                    budget=D(capital)*PATHS[path][i]/100
                    unit_cost=quotes[0][i][0]
                    start_value=q*unit_cost
                    exit_value=q*quotes[-1][i][0]
                    acq=start_value*r+int(q>0)
                    dispose=exit_value*r+int(q>0)
                    claim=q*sum(item[i][2] for item in quotes[1:])
                    guard(q==result[s.lower()] and start_value+acq<=budget<1+(q+1)*unit_cost*(1+r),'sizing')
                    component=exit_value-dispose-start_value-acq+claim
                    legs.append((path,capital,bp,s,budget,q,start_value,acq,exit_value,dispose,claim,component))
                    totalcharge+=acq+dispose
                    claims+=claim
                    gross+=exit_value-start_value
                    total_sale+=exit_value-dispose
                    invested+=start_value+acq
                guard(result['initial_cash']==capital-invested and total_sale==result['sale'],'amounts')
                guard(result['unpaid']==claims and result['net']==gross-totalcharge+claims,'net')
                guard(total_sale+capital-invested==result['proceeds'] and result['paid']==0,'proceeds')
                panels.append(dict(path=path,capital=capital,bp=bp,start=days[0],end=days[-1],inventory=list(qty),
                   invested=invested,idle=result['initial_cash'],three_sleeves_net_before_friction=gross,fees_and_adverse=totalcharge,
                   after_sale=total_sale,proceeds=result['proceeds'],claim=claims,economic_value=value,net_including_claims=value-capital,
                   six_full_months_net=sum(full_change),six_full_months_final=capital+sum(full_change),
                   months_negative=result['loss_months'],months_over_or_equal_4000=result['hits'],worst_month=result['worst_month'],
                   partial_december_net=partial,largest_drawdown_dollars=draw,largest_drawdown_fraction=peakfall,
                   peak_decline_low_day=largest_date,modeled_exits=sum(q>0 for q in qty)))
    guard(len(monthly)==113 and len(rules)==16 and len(legs)==49 and len(daily)==16*len(days)+1,'case count')
    return {'Monthly.csv':as_csv(monthly),'Ledger.csv':L.encode(rules),'Components.csv':as_csv(legs),'Marks.csv':as_csv(daily),
            'Summary.json':as_json(dict(sessions=len(days),covered_from=days[0],covered_until=days[-1],cases=panels,
              monthly_reference=4000,six_full_reference=24000,real_orders=0,withdrawals=0,cash_net=0,
              simulations_share_one_history=True,uses_only_original_source_for_quotes=True))}
def main():
    guard(sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode,'runtime')
    days,quotes,tape=verify_sample()
    files={'LocalInputs.csv':tape,**examine(days,quotes)}
    pins={name:persist(name,b) for name,b in files.items()}
    pins.update({name:sha(get(BASE/name))for name in ('Plan.md','replay.py')})
    print(persist('Replay.json',as_json(pins)),len(days))
    print(files['Ledger.csv'].decode())
if __name__=='__main__':main()
