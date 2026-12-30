"""Independent synthetic execution and custody reconstruction. Exact integer dollars."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
import csv,io,re,hashlib,sys,collections
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from sessions import check,sessions,FIRST,OBSERVED,require_complete,write_or_check,encode

D=Decimal
BASE=10**18      # 12 decimal places for inputs, plus 6 for adjustments
SYMBOLS=('SPY','NVDA','GOOGL')
ALLOCATION={'mix':(8,1,1),'index':(10,0,0),'no_nvda':(8,0,1),'no_googl':(8,1,0)}
COLUMNS='path,capital,bp,period,start,end,spy,nvda,googl,initial_cash,paid,unpaid,sale,proceeds,end_value,net,drawdown,loss_months,hits,worst_month'.split(',')
FIRST_ORDER=date(2014,12,31)
def stamp(b):
    return hashlib.sha256(b).hexdigest()
def fmt(units):
    check(type(units)==int,'integer required')
    q,r=divmod(abs(units),BASE)
    return ('-' if units<0 else '')+str(q)+(f'.{r:018}'.rstrip('0') if r else '')
def numeric(text):
    check(type(text)==str and re.fullmatch(r'[0-9]{1,14}(?:\.[0-9]{1,12})?',text) is not None,'non-plain decimal')
    x,y=D(text).as_integer_ratio()
    q,r=divmod(BASE*x,y)
    check(r==0 and q>=0,'number resolution')
    return q
def asdate(s):
    d=date.fromisoformat(s)
    check(d.isoformat()==s,'date representation')
    return d
@dataclass(frozen=True)
class Row:
    day:date
    symbol:str
    px:int
    factor:int
    dividend:int
    due:date|None
def parse(bytes_,check_dates=True):
    stream=csv.reader(io.StringIO(bytes_.decode('ascii')),strict=True)
    check(next(stream,[])==['day','symbol','close','split','dividend','pay'],'columns')
    rows={}
    for cols in stream:
        check(len(cols)==6,'row length')
        sd,s,pp,rr,cc,dd=cols
        d=asdate(sd)
        if rows:check(d>=next(reversed(rows)),'date order')
        same_day=rows.setdefault(d,{})
        check(s in SYMBOLS and s not in same_day,'symbol')
        px=numeric(pp)
        div=numeric(cc)
        check(px>0 and re.fullmatch(r'[1-9][0-9]{0,4}',rr) is not None,'price or split')
        pay=asdate(dd)if dd else None
        check(pay is None or (pay>=d and div>0),'due date')
        same_day[s]=Row(d,s,px,int(rr),div,pay)
    check(rows and all(set(x)==set(SYMBOLS) for x in rows.values()),'complete symbols')
    if check_dates:require_complete(list(rows))
    return rows
def leg(px,bp,buy):
    check(px>0 and type(bp)==int and bp in {5,20},'rate')
    fee,rest=divmod(px*bp,10000)
    check(rest==0,'basis scale')
    return px+(fee if buy else -fee)
def entry(funds,px,bp):
    cost=leg(px,bp,True)
    num=max(0,(funds-BASE)//cost)
    charged=num*cost+int(num>0)*BASE
    check(0<=charged<=funds<(num+1)*cost+BASE,'funding')
    return num,charged
def closeout(shares,price,bp):
    return shares*leg(price,bp,False)-BASE*int(shares>0)

def window(rows,dates,ends,capital,path,bp,period):
    # Ex payment is an invariant entitlement, regardless of payment timing.
    # Assess receivables only when separating terminal cash from accrued value.
    s,t=dates[0],dates[-1]
    begin=capital*BASE
    free=begin
    qty={}
    for sym,weight in zip(SYMBOLS,ALLOCATION[path],strict=True):
        q,debit=entry(begin*weight//10,rows[s][sym].px,bp)
        free-=debit
        if q:qty[sym]=q
    initial=[qty.get(sym,0)for sym in SYMBOLS]
    check(free>=0,'no borrowing')
    earned=0
    unpaid=0
    peak=prior=begin
    draw=0
    deltas=[]
    for d in dates:
        sale=0
        for sym,held in qty.items():
            obs=rows[d][sym]
            if d>s:
                held*=obs.factor
                qty[sym]=held
                claim=held*obs.dividend
                earned+=claim
                if obs.due is None or obs.due>t:
                    unpaid+=claim
            sale+=closeout(held,obs.px,bp)
        worth=free+sale+earned
        peak=max(peak,worth)
        draw=max(draw,peak-worth)
        if d in ends and d!=s:
            deltas.append(worth-prior)
            prior=worth
    paid=earned-unpaid
    funds=free+paid+sale
    check(0<=paid<=earned and worth==funds+unpaid,'classification')
    check(0<=draw and sum(deltas)==prior-begin,'sum')
    if period=='year':check(len(deltas)==12 and prior==worth,'annual coverage')
    prefix=[path,capital,bp,period,s.isoformat(),t.isoformat(),*initial]
    trailing=[sum(v<0 for v in deltas),sum(v>=4000*BASE for v in deltas),fmt(min(deltas))if deltas else '']
    return dict(zip(COLUMNS,prefix+list(map(fmt,(free,paid,unpaid,sale,funds,worth,worth-begin,draw)))+trailing,strict=True))

def outputs(rows):
    full=sessions(stop=date(2026,12,31))
    ends={d for d,n in zip(full,full[1:]) if d.month!=n.month and FIRST_ORDER<=d<=OBSERVED}
    dates=[d for d in rows if d>=FIRST_ORDER]
    anchors=sorted(ends)
    look={d:i for i,d in enumerate(dates)}
    check(len(anchors)==144 and dates[0]==anchors[0] and dates[-1]>anchors[-1],'boundaries')
    samples=[('continuous',dates)]+[('year',dates[look[a]:look[b]+1]) for a,b in zip(anchors,anchors[12:])]
    check(len(samples)==133,'samples')
    stream=io.StringIO()
    table=csv.DictWriter(stream,fieldnames=COLUMNS,lineterminator='\n')
    table.writeheader()
    for name in ALLOCATION:
        for cap in (8,40000):
            for adverse in (5,20):
                for tag,days in samples:
                    result=window(rows,days,ends,cap,name,adverse,tag)
                    table.writerow(result)
    return stream.getvalue().encode('ascii')

def run():
    check(len(sys.argv)==4 and sys.argv[1]=='artificial','synthetic mode only')
    seal=(HERE/'Method.json').read_bytes()
    check(stamp(seal)==sys.argv[3],'method pin')
    import json
    for file,dig in json.loads(seal)['pins'].items():
        check(stamp((HERE/file).read_bytes())==dig,'method mismatch '+file)
    p=HERE.parent/'Synthetic.csv'
    check(p.is_file() and p.resolve()==p,'source')
    b=p.read_bytes()
    check(stamp(b)==sys.argv[2],'tape pin')
    tape=parse(b)
    digest=write_or_check('FixtureResults.csv',outputs(tape))
    card={'source':stamp(b),'method':stamp(seal),'rows':len(tape)*3,'dates':len(tape),'outputs':2128,
          'scenarios':'artificial','performance_evidence':False,'output':digest}
    print(write_or_check('SyntheticReceipt.json',encode(card)),digest)

if __name__=='__main__':
    check(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site,'runtime')
    run()
