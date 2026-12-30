"""Whole-share passive simulation. Zero broker or market access."""
from pathlib import Path
import io,csv,datetime as dt,hashlib,sys,decimal,json,re
sys.path.insert(0,str(Path(__file__).resolve().parent))
from sessions import dates,endpoints
from decimal import Decimal as D
decimal.getcontext().prec=64
HERE=Path(__file__).resolve().parent
FIRST=dt.date(2014,12,31)
SCENARIO='391750f60f9941305c5bd63f7ff63993dd1cf0a4bae8d79478b247d195315822'
SYMS=('SPY','NVDA','GOOGL')
PATHS={'mix':(80,10,10),'index':(100,0,0),'no_nvda':(80,0,10),'no_googl':(80,10,0)}
FIELDS='path,capital,bp,period,start,end,spy,nvda,googl,initial_cash,paid,unpaid,sale,proceeds,end_value,net,drawdown,loss_months,hits,worst_month'.split(',')
def guard(t,why):
    if not t:raise ValueError(why)
def sha(b):return hashlib.sha256(b).hexdigest()
def output(p,b):
    guard(p.parent==HERE and p.resolve()==p,'target')
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    guard(p.read_bytes()==b,'changed')
    return sha(b)
def records(b,begin,end):
    r=csv.reader(io.StringIO(b.decode('ascii')),strict=True)
    guard(next(r)==['day','symbol','close','split','dividend','pay'],'head')
    span=dates(begin,end)
    guard(span and span[0]==begin and span[-1]==end,'bounds')
    frames=[]
    for day in span:
        quotes={}
        for _ in SYMS:
            line=next(r,None)
            guard(line is not None and len(line)==6,'incomplete session')
            date,sym,v,f,e,p=line
            guard(date==day.isoformat() and sym in SYMS and sym not in quotes,'date or ID')
            for x in v,e:guard(re.fullmatch('[0-9]{1,9}(?:[.][0-9]{1,12})?',x),'syntax')
            guard(f in ('1','2','4','10','20') and D(v)>0,'price or split')
            pay=dt.date.fromisoformat(p)if p else None
            guard(not pay or (pay>=day and D(e)>0 and p==pay.isoformat()),'payment')
            quotes[sym]=(D(v),int(f),D(e),pay)
        frames.append(tuple(quotes[n] for n in SYMS))
    guard(next(r,None) is None,'extra row')
    return span,frames
def buy(amount,price,rate):
    guard(amount>=0 and price>0 and 0<=rate<1,'input')
    offer=price*(1+rate)
    count=int((amount-1)//offer)if amount>=1 else 0
    cost=offer*count+int(count>0)
    guard(0<=cost<=amount<(count+1)*offer+1,'size')
    return count,cost
def sale(count,price,rate):
    guard(type(count)is int and count>=0 and price>0 and 0<=rate<1,'sale')
    return (price*count*(1-rate)-1) if count else D(0)
def simulate(days,tape,monthends,i,j,path,capital,bp,kind,audit=None):
    guard(0<=i<j<len(tape) and len(days)==len(tape),'interval')
    start=D(capital);rate=D(bp)/10000
    holdings=[buy(start*w/100,q[0],rate)for w,q in zip(PATHS[path],tape[i])]
    cash=start-sum(a for _,a in holdings)
    guard(cash>=0,'funded')
    units=[n for n,_ in holdings]
    peak=baseline=start
    worst=D(0)
    paid=unpaid=D(0)
    pending={}
    monthly=[]
    for t in range(i,j+1):
        day=days[t]
        sell=D(0)
        for n,(px,f,d,p) in enumerate(tape[t]):
            if t>i:
                units[n]*=f
                amount=d*units[n]
                if amount>0:
                    unpaid+=amount
                    if p:pending[p]=pending.get(p,D(0))+amount
            sell+=sale(units[n],px,rate)
        for due in [p for p in pending if p<=day]:
            a=pending.pop(due)
            paid+=a;unpaid-=a
        proceeds=cash+paid+sell
        m=proceeds+unpaid
        peak=max(peak,m)
        worst=max(worst,peak-m)
        if t in monthends and t>i:
            monthly.append(m-baseline)
            baseline=m
        if audit is not None:audit.append((day,tuple(units),paid,unpaid,proceeds,m))
    guard(kind!='year' or len(monthly)==12,'months')
    guard(unpaid>=0 and cash>=0 and all(x>=0 for x in units),'coverage')
    return dict(zip(FIELDS,[path,capital,bp,kind,days[i],days[j],*[n for n,_ in holdings],
        cash,paid,unpaid,sell,proceeds,m,m-start,worst,sum(x<0 for x in monthly),
        sum(x>=4000 for x in monthly),min(monthly,default='')],strict=True))
def calculate(days,tape):
    indices=[t for t in endpoints(days) if days[t]>=FIRST]
    guard(indices and days[indices[0]]==FIRST,'start')
    meals=set(indices)
    windows=[('continuous',indices[0],len(days)-1)]+[('year',i,j) for i,j in zip(indices,indices[12:])]
    for kind,i,j in windows:
        for path in PATHS:
            for bp in [5,20]:
                for capital in [8,40000]:
                    yield simulate(days,tape,meals,i,j,path,capital,bp,kind)
def encode(rows):
    file=io.StringIO()
    w=csv.DictWriter(file,fieldnames=FIELDS,lineterminator='\n')
    w.writeheader()
    for row in rows:w.writerow({k:format(v,'f')if type(v)is D else str(v)for k,v in row.items()})
    return file.getvalue().encode('ascii')
if __name__=='__main__':
    guard(sys.dont_write_bytecode and sys.version_info[:2]==(3,12)and sys.flags.isolated and sys.flags.no_site,'isolated')
    guard(sys.argv[1:]==['fixture'],'only synthetic')
    s=(HERE/'Synthetic.csv').read_bytes()
    guard(sha(s)==SCENARIO,'fixture digest')
    d,t=records(s,dt.date(2014,1,2),dt.date(2026,12,28))
    out=list(calculate(d,t))
    guard(len(out)==2128,'fixture count')
    pin=output(HERE/'ArtificialCheck.csv',encode(out))
    print('fixture',len(out),pin)
