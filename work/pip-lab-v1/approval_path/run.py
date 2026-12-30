"""Sealed public reading, additional one hour for follow-ups. Never import a wallet or execute an order."""
import json,sys,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
LAB=HERE.parent
sys.path[:0]=[str(HERE),str(LAB/'screen_size')]
import path as method
import measure as base
day=base.day
prices=base.prices
check=day.check
PARENT='42977f943f97585b44521957d9d50aa62199b4094cf00d66991483e0151ba828'
WINDOWS=[(day.START+1800+i*10800,day.START+12600+i*10800)for i in range(7)]

def design():
    base.verify(PARENT)
    return dict(input=PARENT,clock=WINDOWS,extra_seconds=3600,
                files={file:day.sha(day.blob(HERE/file))for file in ('Plan.md','path.py','run.py','test.py')})
def verify(pin):
    d=day.confirmed(HERE/'Design.json',pin)
    check(type(d['at'])is int and d['at']<WINDOWS[1][0] and day.reader.enc(d['design'])==day.reader.enc(design()))
def put(name,v):
    f=HERE/name
    check(f.resolve()==f and f.parent==HERE)
    value=day.reader.enc(v)+b'\n'
    if not f.exists():
        with f.open('xb')as file:file.write(value)
    check(day.blob(f)==value,'saved evidence conflict')
    return day.sha(value)
def tot(x):return sum(x.values())
def number(x,k):return x.get(k,0)
def summed(x,keys):return sum(number(x,k) for k in keys)
def checkgroup(g,n):
    for k in ('chart','match','quantity','decimals','chart_time','sale_time'):
        check(tot(g[k])==n)
    pair=number(g['match'],'paired')
    check(number(g['chart'],'unavailable')==n-pair==number(g['quantity'],'unavailable'))
    measured=summed(g['quantity'],('same','partial','more'))
    check(number(g['decimals'],'unavailable')==n-measured==number(g['sale_time'],'unavailable'))
    check(n-number(g['chart_time'],'unavailable')==summed(g['chart'],method.RATES))
    comparable=measured-number(g['quantity'],'more')
    for k in method.SETUPS:
        s=g[k]
        for field in ('input','cash','eligible','exact','gain','lots','matched_lots'):
            check(tot(s[field])==n)
        check(number(s['cash'],'unavailable')==n-comparable)
        check(number(s['gain'],'none')==n-summed(g['chart'],method.GAINS))
        check(n-number(s['eligible'],'unavailable')<=number(s['input'],'screen'))
        check(n-number(s['exact'],'unavailable')<=min(number(g['decimals'],'both'),number(g['quantity'],'same')))
        for code in ('over','low'):
            check(number(s['gain'],code)<=number(s['exact'],code)<=number(s['eligible'],code)<=number(s['cash'],code))
            for field,kind in [('cash','lots'),('eligible','matched_lots')]:
                check(number(s[field],code)==summed(s[kind],('same_'+code,'partial_'+code)))
            check(number(s['exact'],code)<=number(s['matched_lots'],'same_'+code))
        for group in ('lots','matched_lots'):
            for lot,count in g['quantity'].items():
                check(count==summed(s[group],[lot+'_'+c for c in ('over','low','unavailable')]))

def validate(result):
    day.fixed_only(result)
    n,p=result['approvals'],result['pools']
    check(result['retained']>=result['entries']>=n>=p and bool(n)==bool(p))
    for h in method.LIMITS:
        d=result[h]
        check(d['all']==method.plus(d['first'],d['repeat']))
        for name,count in [('first',p),('repeat',n-p),('all',n)]:
            checkgroup(d[name],count)
            for setup in method.SETUPS:
                check(d[name][setup]['input']==result['quarter'][name][setup]['input'])
        count=number(d['all']['match'],'paired')
        check(0<=d['distinct']<=d['endpoints']<=count)
        check(d['distinct']<=p and d['largest']<=count<=d['endpoints']*d['largest'])
        check(bool(count)==bool(d['distinct'])==bool(d['largest']))

def scan(i,pin):
    check(0<=i<len(WINDOWS))
    start,end=WINDOWS[i]
    through=end+3600
    check(time.time()>=through+30,'not closed')
    name='Block-%d.json'%i
    check(not(HERE/name).exists())
    verify(pin)
    reader=day.gate.visits()
    parse=reader.parse
    maps=base.constants()
    reader.parse=lambda v:prices.decorate(v,lambda raw:base.lot.item(parse,raw),maps)
    raw,exclusions=reader.source(start,through)
    visits,audit=base.lot.prepare(reader,raw,exclusions,start,through)
    out=method.summary(prices,visits,start,end,audit)
    validate(out)
    verify(pin)
    pin2=put(name,dict(pin=pin,index=i,start=start,end=end,through=through,result=out))
    print('block',i,pin2)
    explain(out)
def explain(total):
    if total is None:
        print('unavailable')
        return
    print('entries approvals pool_periods',total['entries'],total['approvals'],total['pools'])
    for h in method.LIMITS:
        d=total[h]
        a=d['all']
        print(h,'endpoints',d['endpoints'],'max reuse',d['largest'],a['chart'],a['quantity'],'minimum',a['none']['cash'],'exact',a['none']['exact'])
def report(n,pin,hashes):
    check(n in (3,6) and n==len(hashes))
    check(time.time()>=WINDOWS[n][1]+3630)
    verify(pin)
    total=None;missing=[];parts=[]
    for j,k in enumerate(hashes,1):
        p=HERE/('Block-%d.json'%j)
        if k=='missing':
            check(not p.exists());missing.append(j);parts.append(None)
            continue
        row=day.confirmed(p,k)
        start,end=WINDOWS[j]
        check(row==dict(pin=pin,index=j,start=start,end=end,through=end+3600,result=row['result']))
        value=row['result'];validate(value)
        total=value if total is None else method.plus(total,value)
        parts.append(k)
    if total is not None:validate(total)
    h=put('Summary-%d.json'%n,dict(pin=pin,count=n,parts=parts,missing=missing,total=total))
    print('summary',n,h)
    explain(total)
def main(args):
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    if args==['seal']:
        cfg=design()
        t=int(time.time());check(t<WINDOWS[1][0])
        print('sealed',put('Design.json',dict(at=t,design=cfg)))
    elif len(args)==3 and args[0]=='take':scan(int(args[1]),args[2])
    elif len(args)>3 and args[0]=='summary':report(int(args[1]),args[2],args[3:])
    else:raise ValueError('arguments')
if __name__=='__main__':main(sys.argv[1:])
