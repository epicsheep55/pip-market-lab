"""Challenge transaction/cash identities and non-additive realized-gain timing independently."""
import sys,json,csv,hashlib,io
from collections import defaultdict
from decimal import Decimal as D, getcontext
from pathlib import Path
import datetime
getcontext().prec=55
ROOT=Path(__file__).resolve().parent
PIN='bd46354ff310828e62b2f9fad2bb82da2e3efd848b147e8365e96fb62b87f06b'
SYMS=('SPY','BTC','ETH')
FLOOR=D(40000)
TARGET=D(4000)
STR={'span','policy','cost','mode','month','asset','date','phase'}

def check(ok):
    if not ok:raise ValueError('Independent challenge failed')
def equal(x,y):
    check(abs(x-y)<D('1e-22'))
def h(raw):return hashlib.sha256(raw).hexdigest()
def table(name,records,save):
    stream=io.StringIO()
    w=csv.DictWriter(stream,list(records[0]),lineterminator='\n')
    w.writeheader()
    w.writerows(records)
    return output(name,stream.getvalue().encode('ascii'),save)
def output(name,raw,save):
    path=ROOT/name
    check(path.parent==ROOT and path.resolve()==path)
    if save and not path.exists():
        with path.open('xb') as out:out.write(raw)
    check(path.read_bytes()==raw)
    return h(raw)

def read(name,m):
    p=(ROOT/name).read_bytes()
    check(h(p)==m['results'][name])
    for r in csv.DictReader(p.decode('ascii').splitlines()):
        yield tuple(r[k]for k in ['span','policy','cost','mode']),{k:v if k in STR else D(v)for k,v in r.items()}

def replay(ms,orders):
    r0=ms[0]
    out={k:r0[k]for k in ['span','policy','cost','mode']}
    cash=FLOOR
    gross={a:D(0)for a in SYMS}
    holdings={a:D(0)for a in SYMS}
    fees={a:D(0)for a in SYMS}
    net={a:D(0)for a in SYMS}
    spend={a:D(0)for a in SYMS}
    prev=FLOOR
    peak=FLOOR
    worst=D(0)
    changed=D(0)
    draws=D(0)
    previous_due=D(0)
    high=0
    timing=[]
    for i,z in enumerate(ms):
        check(z['month']==(datetime.date(int(ms[0]['month'][:4])+i//12,i%12+1,1)).strftime('%Y-%m'))
        check(z['realized'].is_finite() and z['liquid']>0 and z['cash']>=0)
        current=orders[z['month']]
        extra=z['due'] if i==len(ms)-1 else D(0)
        check(0<=z['due']<=TARGET and z['due']%D('.01')==0)
        check(previous_due<=z['reserve'])
        if z['mode']=='Keep':check(z['due']==z['reserve']==0)
        sales=buys=completed=0
        assigned=set()
        for phase in ['Sell','Buy','End']:
            if phase=='Buy':
                cash-=previous_due
                draws+=previous_due
                check(cash>=0)
                if previous_due>0:check(sum(net.values())>=draws)
            for q in (r for r in current if r['phase']==phase):
                a,amt,fee,qty=q['asset'],q['amount'],q['fee'],q['units']
                check(amt>0 and qty>0 and qty%D('1e-8')==0 and fee>0)
                check((phase,a)not in assigned)
                assigned.add((phase,a))
                check(phase=='End' and i==len(ms)-1 or phase!='End')
                check(str(q['date'])[:7]==z['month'])
                if a=='SPY':
                    equal(fee,D(1)+amt*D('.0005' if q['cost']=='Base' else '.002'))
                else:
                    equal(fee,amt*D('.002' if q['cost']=='Base' else '.005'))
                    check(amt>=5)
                fees[a]+=fee
                if q['phase']=='Buy':
                    check(('Sell',a)not in assigned)
                    buys+=1
                    equal(q['basis'],amt+fee)
                    equal(q['pnl'],D(0))
                    holdings[a]+=qty
                    spend[a]+=amt+fee
                    cash-=amt+fee
                else:
                    check(0<qty<=holdings[a])
                    sales+=1
                    basis=spend[a]*qty/holdings[a]
                    equal(basis,q['basis'])
                    equal(q['pnl'],amt-fee-basis)
                    spend[a]-=basis
                    holdings[a]-=qty
                    completed+=int(not holdings[a])
                    net[a]+=q['pnl']
                    cash+=amt-fee
                check(cash>=0 and spend[a]>=D('-1e-25'))
        check(len(assigned)==len(current) and buys==z['buys'] and sales==z['sales'] and completed==z['closures'])
        previous_due=z['due']
        cash-=extra
        draws+=extra
        if extra>0:check(cash>=FLOOR)
        equal(draws,z['paid'])
        equal(cash,z['cash'])
        equal(sum(spend.values()),z['open_cost'])
        equal(sum(fees.values()),z['fees'])
        equal(sum(net.values()),z['realized'])
        equal(z['cash']+z['open_cost']+draws,FLOOR+z['realized'])
        equal(z['liquid']+draws,z['economic'])
        equal(z['economic']-prev,z['change'])
        mark_change=z['change']
        delta=z['realized']-(ms[i-1]['realized'] if i else D(0))
        timing.append((z['month'],mark_change,delta,delta-mark_change))
        prev=z['economic']
        peak=max(peak,prev)
        worst=max(worst,(peak-prev)/peak)
        high+=int(prev-peak>0)
    check(not any(holdings.values()))
    equal(sum(net.values()),prev-FLOOR)
    equal(cash+draws,prev)
    equal(sum(q['due'] for q in ms),draws)
    equal(sum(r[3]for r in timing),D(0))
    best=max(timing,key=lambda v:v[1])
    low=min(timing,key=lambda v:v[1])
    book_best=max(timing,key=lambda v:v[2])
    ex_pre=[r for r in timing if r[2]>=TARGET and r[1]<TARGET]
    ex_mark=[r for r in timing if r[2]<TARGET and r[1]>=TARGET]
    gain=prev-FLOOR
    out.update(n=len(ms),net=gain,mean=gain/len(ms),cash=cash,paid=draws,full=sum(r['due']==TARGET for r in ms),
        positive=sum(r['due']>0 for r in ms),drawdown=worst,peak=peak,closures=sum(r['closures']for r in ms),
        q4net=sum(r[1]>=TARGET for r in timing),q4realized=sum(r[2]>=TARGET for r in timing),
        q4realized_only=len(ex_pre),q4net_only=len(ex_mark),q4overlap=sum(r[1]>=TARGET and r[2]>=TARGET for r in timing),
        losses=sum(r[1]<0 for r in timing),best_month=best[0],best=best[1],worst_month=low[0],worst=low[1],
        no_best=gain-max(0,best[1]),best_closing=book_best[0],best_recognized=book_best[2],matching_growth=book_best[1],
        prior_recognition=book_best[3],gate=sum(m['gate']for m in ms),fees=sum(fees.values()),refused=sum(m['refused'] for m in ms))
    for a in SYMS:
        out[a+'_contribution']=net[a]
        out[a+'_fees']=fees[a]
    return out
def run(save):
    raw=(ROOT/'Receipt.json').read_bytes()
    check(h(raw)==PIN)
    m=json.loads(raw)
    check(not m['errors'])
    by_month=defaultdict(list)
    for c,t in read('Months.csv',m):by_month[c].append(t)
    orders=defaultdict(lambda:defaultdict(list))
    for c,t in read('Orders.csv',m):orders[c][t['month']].append(t)
    check(set(orders)<=set(by_month) and len(by_month)==252)
    checks=[]
    for c,data in by_month.items():
        check(set(orders[c])<={t['month'] for t in data})
        checks.append(replay(data,orders[c]))
    for k in ['months','orders']:check(m[k]==sum(1 for _ in read(k.title()+'.csv',m)))
    result={'seal':m['seal'],'source':PIN,'independent_checks':len(checks),'rows':m['months'],'orders':m['orders'],
        'checksum':table('Checks.csv',checks,save),'script':h(Path(__file__).read_bytes())}
    pin=output('CrossCheck.json',(json.dumps(result,sort_keys=True,indent=2)+'\n').encode(),save)
    print(pin)
    for r in checks:
        if (r['policy']=='Gate' and r['mode']=='Keep' and r['cost']=='Base') or (r['span']=='Long' and r['policy'] in ('Mix','Gate','Index','GateCore','GateBTC','GateETH')):
            print(' '.join(str(round(r[k],2))if type(r[k])==D else str(r[k])for k in ('span','policy','cost','mode','mean','net','paid','full','q4net','q4realized','q4realized_only','best_closing','best_recognized','matching_growth','closures')))
if __name__=='__main__':
    check(sys.argv[1:]in (['save'],['verify']))
    run(sys.argv[1]=='save')
