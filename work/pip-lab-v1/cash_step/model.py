"""Conditional first-three-company study. January buys and settled gains. No network."""
from pathlib import Path
from datetime import date
from decimal import Decimal as D, getcontext, ROUND_HALF_UP
import csv,hashlib,io,json,sys
getcontext().prec=64
D0=D(0)
H=Path(__file__).resolve().parent
L=H.parent
M=L/'teams/monthly_test'
A=L/'teams/december_three/Register.csv'
P=H/'Plan.md'
START=D(40000)
BILL=D(4000)
RATES={'standard':D('.0005'),'high':D('.002')}
def check(ok,why):
    if not ok: raise ValueError(str(why))
def near(a,b):
    check(abs(a-b)<D('1e-40'),(a,b))
def fmt(v,n=2):return str(v.quantize(D(1).scaleb(-n),rounding=ROUND_HALF_UP))
def js(data):return (json.dumps(data,indent=1,sort_keys=True,allow_nan=False)+'\n').encode()
def hashof(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def csvrows(path):
    with path.open(encoding='utf-8-sig',newline='')as f:return list(csv.DictReader(f))
def encode(rows):
    b=io.StringIO(newline='')
    w=csv.DictWriter(b,fieldnames=rows[0],lineterminator='\n')
    w.writeheader()
    for x in rows:
        check(x.keys()==rows[0].keys(),'fields')
        w.writerow({k:fmt(n,9) if type(n)==D else n for k,n in x.items()})
    return b.getvalue().encode()
def keep(file,b,write):
    if write:
        with file.open('xb')as f:f.write(b)
    check(file.read_bytes()==b,('evidence changed',file))
def seal():
    inputs={A:'e05e7fd2db290323ebe5047ee4b8cd30b9635c035f0b2164f7517732cd4797ea',
       M/'Receipt.json':'bcf0b582090dc51c16733165e143995d1f2ed5b4eeeedc7700abbd40365a0a76'}
    for p,d in inputs.items():check(hashof(p)==d,p)
    items=json.loads((M/'Receipt.json').read_bytes())['files']
    for k in ['Factors.csv','Yields.csv','Settlement.csv','Years.csv','Summary.json','cash_dates/Coverage.csv','Plan.md']:
        inputs[M/k]=items[k]
    for k in [P,H/'model.py',H/'test.py']:inputs[k]=hashof(k)
    for p,d in inputs.items():check(hashof(p)==d,p)
    return {p.relative_to(L).as_posix():d for p,d in inputs.items()}

YEARS=range(2016,2026)
def import_data():
    series=csvrows(M/'Factors.csv')
    div=csvrows(M/'Yields.csv')
    roster={(int(k['year']),int(k['rank'])):k for k in csvrows(A) if int(k['rank'])<=3}
    check(len(roster)==30 and len(series)==390 and len(div)==62,'coverage')
    months={}
    factors={}
    holdings={}
    for y in YEARS:
        bundle=[roster[y,k]for k in [1,2,3]]
        holdings[y]=[x['ticker']for x in bundle]
        check(len(set(holdings[y]))==3,'names')
        for x in bundle:
            check(x['published']<x['start']<x['end'],'signal chronology')
            g=[r for r in series if int(r['year'])==y and r['ticker']==x['ticker']]
            g.sort(key=lambda r:int(r['month']))
            check([int(v['month'])for v in g]==list(range(13)),'every period')
            check(g[0]['day']==x['start'] and g[12]['day']==x['end'],'dates')
            q=[D(u['price_factor'])for u in g]
            check(q[0]==1 and min(q)>0,'invalid prices')
            factors[y,x['ticker']]=q
            for m in range(13):
                t=g[m]['day']
                check(t==months.setdefault((y,m),t),'same mark')
                if m:
                    check(t.startswith(f'{y}-{m:02d}-')and g[m-1]['day']<t,'price calendar')
                    date.fromisoformat(t)
        if y>2016:check(months[y,0]==months[y-1,12],'missing reset date')
    actions=[]
    for x in div:
        y,t=int(x['year']),x['ticker']
        ex,pay,z=x['ex_date'],x['pay_date'],D(x['yield_on_entry'])
        check(t in holdings[y] and months[y,0]<ex<=months[y,12] and ex<=pay and z>0,'distribution')
        date.fromisoformat(ex)
        date.fromisoformat(pay)
        actions.append((y,t,ex,pay,z))
    check(len(set(actions))==len(actions),'duplicate')
    resets=[r for r in csvrows(M/'Settlement.csv') if (r['omit'],r['cost'],r['policy'])==('none','standard','keep')]
    check(len(resets)==10,'sales')
    release={int(t['sale'][:4]):t['settlement'] for t in resets}
    for y in YEARS:
        check([t['sale']for t in resets if t['sale']==months[y,12]]==[months[y,12]],'correct December')
        check(months[y,12]<release[y]<(months[y+1,1] if y<2025 else '2026-01-31'),'settlement gap')
    return (months,factors,holdings,actions,release)

class Split:
    def __init__(self,kind):
        check(kind in ('reinvest','save','spend'),'scenario')
        self.kind=kind
        self.peak=START
        self.out=self.core=self.spent=D0
        self.first=None
        self.active=False
    def settle(self,cash,day):
        realized=cash+self.out
        if self.kind=='reinvest':return cash,D0
        if not self.active and realized>=2*START:
            self.active=True
            self.first=day
        increase=max(D0,realized-self.peak)if self.active else D0
        amt=increase*D('.80')
        check(D0<=amt<=cash,'transfer')
        if increase:self.peak=realized
        self.out+=amt
        self.core+=amt
        near(self.core+self.spent,self.out)
        return cash-amt,amt
    def pay(self,year):
        if self.kind!='spend' or year<2021:return D0
        if self.core<START+BILL:return D0
        self.spent+=BILL
        self.core-=BILL
        check(self.core>=START,'protected cash')
        return BILL

def release_claims(claims,when):
    now=sum((x[1]for x in claims if x[0]<when),D0)
    keep=[x for x in claims if x[0]>=when]
    return now,keep

def stage(cash,basket,rate):
    budget=cash/3
    strike=(budget-1)/(1+rate)
    check(strike>=25 and len(set(basket))==len(basket) and len(basket)in (2,3),'purchase')
    charge=1+strike*rate
    near(budget,strike+charge)
    return (3-len(basket))*budget,strike,charge*len(basket)

def solve(db,tag,omit,mode):
    days,prices,holdings,actions,release=db
    rate=RATES[tag]
    a=Split(mode)
    cash=last=START
    pending=fees=total=D0
    claims=[]
    bought=dist=0
    rows=[]
    starts=[]
    for y in range(2016,2027):
        day=days[2016,0] if y==2016 else release[y-1]
        available,claims=release_claims(claims,day)
        cash+=available+pending
        pending=D0
        waiting=sum((x[1]for x in claims),D0)
        realized=cash+a.out
        cash,to_core=a.settle(cash,day)
        near(last,cash+a.core+waiting)
        starts.append(dict(cost=tag,omit=omit,mode=mode,year=y,decision=day,settled=realized,
                           previous_unpaid=waiting,transfer=to_core,core=a.core,locked=min(START,a.core),
                           growth=cash,out=a.out,spent=a.spent,net=cash+a.core+waiting))
        if y==2026:break
        slots=[k for k in holdings[y] if k!=omit]
        cash,notional,buy=stage(cash,slots,rate)
        bought+=len(slots)
        fees+=buy
        for m in range(1,13):
            when=days[y,m]
            for taxyear,code,ex,pay,yield_rate in actions:
                if taxyear==y and code in slots and m>=2 and days[y,m-1]<ex<=when:
                    claims.append((pay,notional*yield_rate/prices[y,code][1]))
                    dist+=1
            paid_now,claims=release_claims(claims,when)
            cash+=paid_now
            unpaid=sum((x[1]for x in claims),D0)
            gross=sum(notional*prices[y,code][m]/prices[y,code][1]for code in slots)
            trade=gross*rate+len(slots)
            liquidation=gross-trade
            check(liquidation>=0 and cash>=0,'solvent')
            if m==12:
                pending,liquidation=liquidation,D0
                fees+=trade
            paid=a.pay(y)
            near(a.spent+a.core,a.out)
            end=cash+pending+liquidation+unpaid+a.core
            change=end-last+paid
            total+=change
            near(START+total,end+a.spent)
            rows.append(dict(cost=tag,omit=omit,mode=mode,year=y,month=m,date=when,liquidate=liquidation,
              growth_cash=cash,awaiting_sale=pending,awaiting_dividend=unpaid,dividend_paid=paid_now+available if m==1 else paid_now,
              core=a.core,locked=min(START,a.core),paid=paid,spent=a.spent,net=end,gain=change,fee=buy if m==1 else trade if m==12 else D0))
            last=end
    near(sum(k['fee'] for k in rows),fees)
    check(len(rows)==120 and len(starts)==11,'calendar')
    misses=[r for r in rows[60:]if mode=='spend' and not r['paid']]
    restored=last>=rows[59]['net']
    stat=dict(months12=interval(rows[:12]),months16=interval(rows[:16]),later=interval(rows[12:]),full=interval(rows),
      saved=fmt(rows[59]['net']),end=fmt(last),growth_goal=last>=520000 if mode!='spend' else None,
      recovered=restored,paid=int(a.spent),bills=int(a.spent/BILL),
      first_miss=misses[0]['date'] if misses else None,
      bill_goal=restored and not misses if mode=='spend' else None,first_transfer=a.first,
      spent_period_gain=fmt(last-rows[59]['net']+a.spent),
      fees=fmt(fees),completed=bought,dividends=dist,core_at_end=fmt(rows[-1]['core']),locked_at_end=fmt(rows[-1]['locked']),
      core_settled=fmt(a.core),protected_settled=fmt(min(a.core,START)),active_settled=fmt(cash),
      cumulative_transfer=fmt(a.out),settled_on=day,unreceived=fmt(waiting))
    return rows,starts,stat

def interval(r):
    best=r[0]['net']+r[0]['spent']-r[0]['gain']
    base=best
    dd=D0
    at=None
    for row in r:
        v=row['net']+row['spent']
        best=max(best,v)
        if 1-v/best>dd:
            dd=1-v/best
            at=row['date']
    gains=[x['gain']for x in r]
    loss=[x for x in r if x['gain']<0]
    worst=min(loss,key=lambda x:x['gain']) if loss else None
    near(sum(gains),v-base)
    return dict(n=len(r),end=fmt(r[-1]['net']),net_profit=fmt(sum(gains)),avg=fmt(sum(gains)/len(gains)),
                hits=sum(n>=4000 for n in gains),positive=sum(n>0 for n in gains),negative=len(loss),
                first_loss=loss[0]['date'] if loss else None,
                worst=fmt(worst['gain']) if worst else None,worst_on=worst['date'] if worst else None,
                drawdown_pct=fmt(dd*100,4),drawdown_to=at)

def all_cases(data):
    stats={}
    ledger=[]
    moves=[]
    ref=json.loads((M/'Summary.json').read_bytes())
    control=csvrows(M/'Years.csv')
    for tag in RATES:
        for omit in ('none','AMD'):
            nested={}
            for mode in ('reinvest','save','spend'):
                rows,starts,val=solve(data,tag,omit,mode)
                ledger+=rows
                moves+=starts
                nested[mode]=rows,starts,val
                stats[f'{tag}/{omit}/{mode}']=val
            a,b,c=nested['reinvest'][0],nested['save'][0],nested['spend'][0]
            for x,y,z in zip(a,b,c,strict=True):
                for k in ['liquidate','growth_cash','awaiting_sale','awaiting_dividend','gain']:
                    near(y[k],z[k])
                near(y['net'],z['net']+z['spent'])
                if x['year']==2016:near(x['net'],y['net'])
            baseline=ref[f'{omit}/{tag}/keep']
            matched=[v for v in control if v['omit']==omit and v['cost']==tag and v['policy']=='keep']
            check(len(matched)==10 and fmt(D(matched[-1]['net']))==baseline['end'],'earlier comparison')
            stats[f'{tag}/{omit}/reinvest']['earlier']=baseline['end']
            stats[f'{tag}/{omit}/reinvest']['change_vs_earlier']=fmt(a[-1]['net']-D(matched[-1]['net']))
    return {'Months.csv':encode(ledger),'Settlements.csv':encode(moves),'Results.json':js(stats)}

def main(args):
    check(sys.version_info[:2]==(3,12)and sys.flags.no_site and sys.flags.isolated and sys.flags.dont_write_bytecode,'use Python 3.12 -B -I -S')
    check(args in (['seal'],['record'],['check']),'mode')
    lock=H/'Freeze.json'
    keep(lock,js(seal()),args==['seal'])
    print('freeze',hashof(lock))
    if args==['seal']:return
    out=all_cases(import_data())
    refs={lock.name:hashof(lock)}
    for k,b in out.items():
        keep(H/k,b,args==['record'])
        refs[k]=hashof(H/k)
    keep(H/'Receipt.json',js(refs),args==['record'])
    print('receipt',hashof(H/'Receipt.json'))
    for k,x in json.loads(out['Results.json']).items():
        print(k,x['end'],x['first_transfer'],x['core_settled'],x['bills'],x['full']['drawdown_pct'])
if __name__=='__main__':main(sys.argv[1:])
