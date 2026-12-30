"""A fresh account per historical start. Local data only, no connection or execution."""
from decimal import Decimal as D, ROUND_DOWN, ROUND_HALF_EVEN,localcontext
from pathlib import Path
from hashlib import sha256
from statistics import median
from collections import Counter
import csv,io,json,runpy,sys

HERE=Path(__file__).resolve().parent
GOAL={12:D(88000),16:D(104000)}
OPENING=D(40000)
TICKERS=('BNB','BTC','ETH')
def require(x,why):
    if not x:raise ValueError(why)
def digest(path):return sha256(path.read_bytes()).hexdigest()
def encode(d):return (json.dumps(d,sort_keys=True,indent=1,allow_nan=False)+'\n').encode('ascii')
def amount(x):
    return None if x is None else format(x,'.12f')

def inputs():
    freeze=json.loads((HERE/'Freeze.json').read_bytes())
    require(freeze['inputs']['Plan.md']=='68956205ff2c58bdd6d1f6983b4306427b5d937677644daa748f5f40f0bf29bd','decision')
    for path,pin in freeze['inputs'].items():require(digest(HERE/path)==pin,'source changed')
    source=runpy.run_path(str(HERE/'../../../pulse33/robustness/replay.py'))
    require(source['FIXED']==TICKERS and source['COSTS']==dict(Base=D('.002'),Stress=D('.005')),'terms')
    prices,limits=source['archive']()
    calendar=source['schedule'](prices)
    require(len(calendar)==83 and calendar[0].month=='2020-01'and calendar[-1].month=='2026-11','calendar')
    return source,prices,limits,calendar

def settle(rows,how,rate,src,market,limits,omit=None):
    require(how in ('Fixed','Hold') and len(rows) in GOAL and omit in (None,*TICKERS),'invalid case')
    step=src['DAY']
    cash=peak=previous=OPENING
    draw=fees=D(0)
    pnl=Counter()
    held={}
    movements=[]
    buys=skips=sold=0
    for i,period in enumerate(rows):
        day=period.signal
        if i:require(day==rows[i-1].exit,'gap')
        cap=(cash/D(10)).quantize(D('.01'),rounding=ROUND_DOWN)
        while day<period.exit:
            day+=step
            if day==period.entry and (i==0 or how=='Fixed'):
                for s in TICKERS:
                    if s==omit:continue
                    price=market[s][day].opening
                    qty=src['units'](cap,price,rate,limits[s])
                    if src['refusal'](qty,price,limits[s],market[s][day-step].volume):
                        skips+=1
                        continue
                    gross=qty*price
                    fee=gross*rate
                    charge=gross+fee
                    require(0<charge<=cap<=cash and s not in held,'outlay')
                    held[s]=(qty,charge)
                    cash-=charge
                    fees+=fee
                    buys+=1
            if day==period.exit and (how=='Fixed' or i==len(rows)-1):
                for s,(qty,debit) in sorted(held.items()):
                    px=market[s][day].close
                    why=src['refusal'](qty,px,limits[s],market[s][day-step].volume)
                    if why:
                        return dict(status='unpriced',why=s+' '+day.isoformat()+' '+why,skips=skips,sold=sold,
                                    ending=None,fees=None,dd=None,hits=None,pnl={},gain_ex_best=None)
                    gross=px*qty
                    paid=rate*gross
                    cash+=gross-paid
                    fees+=paid
                    pnl[s]+=gross-paid-debit
                    sold+=1
                held.clear()
            value=cash+sum((qty*market[s][day].close*(1-rate) for s,(qty,_) in held.items()),D(0))
            peak=max(peak,value)
            draw=max(draw,(peak-value)*100/peak)
            require(cash>=0 and value>=0,'borrowing')
        movements.append(value-previous)
        previous=value
    require(not held and buys==sold and previous==cash,'unreconciled shares')
    require(abs(sum(pnl.values())+OPENING-cash)<D('1e-23') and abs(sum(movements)+OPENING-cash)<D('1e-23'),'money')
    return dict(status='settled' if sold else 'cash',why='',skips=skips,sold=sold,ending=cash,dd=draw,
                fees=fees,hits=sum(v>=4000 for v in movements),pnl=dict(pnl),gain_ex_best=cash-OPENING-max(D(0),max(movements)))
def run():
    r,prices,limits,sessions=inputs()
    all_rows=[]
    summary=[]
    for h,want in GOAL.items():
        n=len(sessions)-h+1
        require(n=={12:72,16:68}[h],'number of starts')
        for method in ('Fixed','Hold'):
            group=[]
            for ix in range(n):
                series=sessions[ix:ix+h]
                for tier,rate in r['COSTS'].items():
                    base=settle(series,method,rate,r,prices,limits)
                    ok=base['status']=='settled' and base['ending']>=want
                    best=''
                    secondary=None
                    if ok:
                        best=min(base['pnl'],key=lambda s:(-base['pnl'][s],s))
                        secondary=settle(series,method,rate,r,prices,limits,best)
                    row=dict(method=method,horizon=h,start=series[0].month,end=series[-1].month,cost=tier,
                             status=base['status'],reason=base['why'],required=str(want),ending=amount(base['ending']),
                             fees=amount(base['fees']),drawdown_pct=amount(base['dd']),meets=int(ok),months_at_goal=base['hits'],
                             omitted_asset=best,omitted_result=secondary['status'] if secondary else '',
                             omitted_ending=amount(secondary['ending']) if secondary else None,
                             omitted_meets=int(secondary['status']=='settled' and secondary['ending']>=want) if secondary else None,
                             gain_less_best_month=amount(base['gain_ex_best']),
                             less_best_meets=int(base['gain_ex_best']>=want-OPENING) if base['gain_ex_best'] is not None else None,
                             closed_sales=base['sold'],refused_buys=base['skips'])
                    all_rows.append(row)
                    group.append(row)
            sides={}
            for cost in r['COSTS']:
                cases=[q for q in group if q['cost']==cost]
                priced=[q for q in cases if q['status']=='settled']
                balance=[D(q['ending']) for q in priced]
                winners=[q for q in priced if q['meets']]
                require(len(cases)==n==len(set(q['start'] for q in cases)),'duplicates')
                sides[cost]=dict(settled=len(priced),held=n-len(priced),
                    hits=len(winners),hit_every_month=sum(q['months_at_goal']==h for q in priced),
                    above_cash=sum(v>OPENING for v in balance),below_cash=sum(v<OPENING for v in balance),
                    low=amount(min(balance)) if priced else None,median=amount(median(balance)) if priced else None,
                    high=amount(max(balance)) if priced else None,most_drawdown=amount(max(D(q['drawdown_pct']) for q in priced)) if priced else None,
                    skipped=sum(q['refused_buys'] for q in cases),hits_without_top_asset=sum(q['omitted_meets'] for q in winners),
                    asset_omissions_held=sum(q['omitted_result']!='settled' for q in winners),
                    hits_without_top_month=sum(q['less_best_meets'] for q in winners),
                    omitted=Counter(q['omitted_asset'] for q in winners))
            both=[(i,group[2*i]['start']) for i in range(n) if all(row['meets'] for row in group[2*i:2*i+2])]
            independent=[]
            for i,month in both:
                if not independent or i>=independent[-1][0]+h:independent.append((i,month))
            summary.append(dict(method=method,horizon=h,required=str(want),starts=n,tiers=sides,
                met_at_both=[name for _,name in both],paired_count=len(both),non_overlapping_limit=len(independent),
                first_nonoverlapping=[name for _,name in independent],from_2022=sum(name>='2022-01' for _,name in both),
                eligible_from_2022=n-24,
                both_after_asset_omission=sum(all(q['omitted_meets'] for q in group[2*i:2*i+2]) for i,_ in both),
                both_after_month_subtraction=sum(all(q['less_best_meets'] for q in group[2*i:2*i+2]) for i,_ in both)))
    require(len(all_rows)==560 and len(summary)==4,'coverage')
    return summary,all_rows
def calculate():
    with localcontext(prec=50,rounding=ROUND_HALF_EVEN):
        result,rows=run()
        output=io.StringIO(newline='')
        writer=csv.DictWriter(output,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    blob=output.getvalue().encode('ascii')
    report=dict(exploratory=True,observations_added=0,orders=0,eight_sales=0,cohorts=len(rows),
                starting='40000',cash_benchmark='40000',currency='USDT assumed at par',assumes_reinvestment=True,
                prior_data=True,withdrawals=0,plan=digest(HERE/'Freeze.json'),reader=digest(HERE/'starts.py'),
                csv_sha256=sha256(blob).hexdigest(),groups=result)
    return {'Starts.csv':blob,'Summary.json':encode(report)}
if __name__=='__main__':
    require(__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,'isolated Python')
    require(sys.argv[1:]in (['save'],['verify']),'choose save or verify')
    files=calculate()
    for name,expected in files.items():
        path=HERE/name
        if sys.argv[1]=='save':
            with path.open('xb') as fh:fh.write(expected)
        require(path.read_bytes()==expected,'output changed')
    print(files['Summary.json'].decode('ascii'))
