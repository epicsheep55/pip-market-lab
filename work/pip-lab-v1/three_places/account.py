"""One account, up to three non-overlapping slots. All dollars in millionths."""
from datetime import date
from fractions import Fraction
from collections import Counter, namedtuple
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from prices import NAMES, DATES, DAY, HOME, read, save, digest, must, table
WINDOWS={'early':(date(2020,1,1),date(2023,12,31)),'later':(date(2024,1,1),date(2026,11,30))}
RATES={'standard':(20,3100),'stress':(50,6200)}
CAPITAL=8_000_000
TICKET=620_000
Lot=namedtuple('Lot','date px amount')
MODES=('Keep','Replace','Reset','Hold','BTC','Cash')
def can_debit(amount,flat,settled,free):
    debit=amount+2*flat
    return debit<=free and debit<=820000 and 10*debit<=settled
def values(lot,value,bps,flat):
    raw=lot.amount*value
    gross=raw//lot.px
    credit=raw*(10000-bps)**2//(100000000*lot.px)
    return gross-lot.amount, credit-lot.amount-2*flat, credit
def weekly(px,names,d):
    last,prior=d-2*DAY,d-30*DAY
    score={t:Fraction(px[t][last].c,px[t][prior].c)for t in names}
    ranks=sorted(score,key=lambda t:(-score[t],t))
    rising=[t for t in ranks if score[t]>1]
    return rising,2*len(rising)>=len(names)
def run(px,window,cost,mode,excluded=''):
    lo,hi=WINDOWS[window]
    rate,flat=RATES[cost]
    names=[t for t in NAMES if t!=excluded]
    executable=mode in ('Keep','Reset','Replace')
    key=dict(window=window,cost=cost,mode=mode,excluded=excluded)
    free=settled=peak=CAPITAL
    worst=0;decline=Fraction();peak_date=lo
    greatest=lowest=lo
    all_prices=[];orders=[];denied=[];votes=[]
    lots={};unreal=0;peak_positions=held_days=lot_days=0
    days=[d for d in DATES if lo<=d<=hi]
    initial=next(d for d in days if d.weekday()==0)
    def sell(t,v,why):
        nonlocal free,settled
        lot=lots.pop(t)
        gross,net,proceeds=values(lot,v,rate,flat)
        free+=proceeds
        settled+=net
        sold.add(t)
        orders.append(dict(**key,ticker=t,entry=str(lot.date),exit=str(day),reason=why,stake=lot.amount,
            gross=gross,net=net,cash=free,costs=gross-net,fixed=2*flat,credit=proceeds,
            realized=settled,sequence=len(orders)+1,elapsed=(day-lot.date).days))
    def buy(t,amount=TICKET):
        nonlocal free
        must(t not in lots and len(lots)<3,'capacity')
        debit=amount+2*flat
        if executable and not can_debit(amount,flat,settled,free):
            denied.append(dict(**key,date=str(day),ticker=t,free=free,settled=settled,required=debit,limit=settled//10));return
        free-=debit
        lots[t]=Lot(day,px[t][day].o,amount)
    for day in days:
        sold=set()
        monday=day.weekday()==0 and (hi-day).days>=6
        if executable:
            for t in sorted(lots):
                if 100*px[t][day].o<=85*lots[t].px:sell(t,px[t][day].o,'gap')
            if monday:
                rising,broad=weekly(px,names,day)
                keep=rising[:{'Keep':5,'Replace':3,'Reset':0}[mode]]
                for t in sorted(lots):
                    if t not in keep:
                        reset=mode=='Reset'
                        sell(t,px[t][day].o,'reset' if reset else 'rank')
                        if reset:sold.remove(t)
                if broad:
                    for t in rising[:3]:
                        if len(lots)==3:break
                        if t not in lots and t not in sold:buy(t)
                if not excluded:votes.append(dict(**key,date=str(day),known_close=str(day-2*DAY),
                        positive=len(rising),top3=' '.join(rising[:3]),open_after=' '.join(sorted(lots))))
        elif day==initial:
            if mode=='Hold':
                for t in ('BTC','ETH','BNB'):buy(t)
            elif mode=='BTC':buy('BTC',3*TICKET)
        peak_positions=max(peak_positions,len(lots))
        held_days+=int(bool(lots));lot_days+=len(lots)
        if executable:
            for t in sorted(lots):
                if px[t][day].l*100<=lots[t].px*85:sell(t,Fraction(85*lots[t].px,100),'stop')
        if day==hi:
            for t in sorted(lots):sell(t,px[t][day].c,'end')
        must(free>=0 and free+sum(l.amount+2*flat for l in lots.values())==settled,'cash identity')
        marked=free+sum(values(lot,px[t][day].c,rate,flat)[2]for t,lot in lots.items())
        if marked>=peak:peak=marked;peak_date=day
        dist=peak-marked
        worst=max(worst,dist)
        if Fraction(dist,peak)>decline:
            decline=Fraction(dist,peak)
            greatest=peak_date;lowest=day
        all_prices.append(dict(**key,date=str(day),positions=len(lots),cash=free,settled=settled,
                        equity=marked,high=peak,draw=dist))
    must(not lots and settled==free and sum(r['net']for r in orders)==settled-CAPITAL,'end')
    best=max(orders,key=lambda r:r['net'],default=None)
    annual={str(n):0 for n in range(lo.year,hi.year+1)}
    assets=Counter()
    for row in orders:
        annual[row['exit'][:4]]+=row['net'];assets[row['ticker']]+=row['net']
    high_close=next(r['high'] for r in all_prices if r['date']==str(greatest))
    recovery=next((r['date']for r in all_prices if r['date']>str(lowest) and r['equity']>=high_close),None) if decline else None
    summary=dict(**key,sales=len(orders),wins=sum(r['net']>0 for r in orders),gross=sum(r['gross']for r in orders),
        final=settled,net=settled-CAPITAL,fees=sum(r['costs']for r in orders),rejected=len(denied),missing=0,
        stops=sum(r['reason']in ['stop','gap'] for r in orders),without_best=settled-CAPITAL-(best['net']if best else 0),
        without_year=settled-CAPITAL-max(0,*annual.values()),best=best,per_year=annual,per_asset=dict(assets),
        max_positions=peak_positions,held_days=held_days,lot_days=lot_days,peak=peak,worst_usd_micro=worst,drawdown_pct=round(float(100*decline),9),
        from_peak=str(greatest),trough=str(lowest),recovery=recovery)
    return summary,orders,all_prices,denied,votes
def compose(output):
    px,src=read('check')
    must(src=='ec0613849d7e144feb07d2ba2b755a21f737d2e7e0cc6462ba29ef45f2b6cea8','source changes')
    rows=[];sales=[];marks=[];denials=[];decisions=[]
    for w in WINDOWS:
        for c in RATES:
            for m,x in [(m,'')for m in MODES]+[('Keep',t)for t in NAMES]:
                obj,s,d,r,v=run(px,w,c,m,x)
                rows.append(obj);sales.extend(s);denials.extend(r)
                if not x:marks.extend(d);decisions.extend(v)
    artifacts={k:save(k,table(y),output)for k,y in [('Sales.csv',sales),('Daily.csv',marks),('Declined.csv',denials),('Decisions.csv',decisions)]}
    artifacts['Accounts.json']=save('Accounts.json',rows,output)
    return rows,artifacts
if __name__=='__main__':
    must(sys.version_info[:2]==(3,12)and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,'interpreter')
    mode=sys.argv[1]
    if mode=='lock':
        print(save('Code.json',{x:digest((HOME/x).read_bytes())for x in ['Plan.md','Source.json','prices.py','account.py']},'save'))
    else:
        save('Code.json',{x:digest((HOME/x).read_bytes())for x in ['Plan.md','Source.json','prices.py','account.py']},'check')
        rows,files=compose(mode)
        print(save('Computed.json',files,mode),len(rows))
        for x in rows:
            if not x['excluded'] and x['mode']!='Cash':
                print(x['window'],x['cost'],x['mode'],x['sales'],x['final'],x['without_best'],x['rejected'])
