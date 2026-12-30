"""One quote model per price tape. Hold market, charge, clock and exact sizing apart."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from pick import *
from itertools import product
from score import account as once
PICKS='ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c'
H=v.H
TERMS=(0,200)
MODES=('daily','continuation')
def audit():
    assert hashed(X/'Choices.json')==PICKS
    pick=data(X/'Choices.json')
    assert pick['inputs']==hashed(X/'Inputs.json') and data(X/'Inputs.json')==seal()
    for name,h in pick['files'].items():assert hashed(X/name)==h
    assert hashed(HERE/'feasible/Agreement.json')=='ef25adacacfeae71695186de4b8a8237feb92ae13e3a32087d18f9042fe6e3a7'
    for scope,initial in [('feasible','first'),('continuation','operator')]:
        f=HERE/scope
        r=data(f/'Agreement.json')
        if scope=='continuation':assert hashed(f/'Agreement.json')=='4352f1fad4c9fa19863d510790f8ad9ba70ee2d7384eaa03c4cd6319b698b7d6'
        assert r[initial]==hashed(f/'Receipt.json')
        for name,h in data(f/'Receipt.json')['files'].items():assert hashed(f/name)==h
    assert hashed(HERE2/'Missing-agreement.json')=='4ededfd75edc1cf47b7312b2c9037189c600852a5ad6f5a5079fcedb87b861c5'
    assert data(HERE2/'Missing-agreement.json')['first']==hashed(HERE2/'Missing-receipt.json')
    assert data(HERE2/'Missing-receipt.json')['files']['Missing-sales.csv']==hashed(HERE2/'Missing-sales.csv')
    return {path.relative_to(HERE).as_posix():hashed(path)for path in (
     X/'Choices.json',X/'costs.py',HERE/'score.py',HERE/'feasible/Agreement.json',HERE2/'Missing-agreement.json',
     HERE2/'Agreement.json',HERE2/'day.py',HERE2/'missing.py',HERE/'transfer/Receipt.json')}
def previous():
    # k = execution source, extra charge, decision time, symbol.
    day1={}
    long={}
    blocked=set()
    def add(k,status,r):
        if r:integrity(r,k[2],k[1])
        assert day1.setdefault(k,(status,r,'archive'))[:2]==(status,r)
    first,extended=runpy.run_path(str(HERE2/'missing.py'))['reuse'](None)
    for (p,m,d,s),(flag,r,_)in first.items():
        if p=='later'and m in TERMS and L<=v.epoch(d)<U-25*H:add(('kucoin',m,d,s),flag,r)
    for r in rows(HERE/'transfer/Sales.csv'):
        if r['period']not in SOURCES2.values()or int(r['micro'])not in TERMS:continue
        name=next(n for n,x in SOURCES2.items()if x==r['period'])
        if v.terms(D(r['closed'])-D(r['net']))<TICKET:continue
        k=(name,int(r['micro']),r['decision'],r['symbol'])
        q=norm(dict(r,units=r['quantity'],sell=r['sale']))
        add(k,'ok',q)
    for source in ('continuation/Sales.csv','continuation/Missing-sales.csv','feasible/Sales.csv'):
        for r in rows(HERE/source):
            if r['period']not in ('later','recent')or int(r['micro'])not in TERMS:continue
            if not L<=v.epoch(r['decision'])<U-25*H:continue
            if v.terms(D(r['settled'])-D(r['net']))!=TICKET:continue
            k=('kucoin',int(r['micro']),r['decision'],r['symbol'])
            rec=norm(r)
            n=int(r.get('extended',r.get('renewals','0')))
            if n==0:add(k,'ok',rec)
            if r.get('mode')=='daily':continue
            if v.epoch(rec[0])+(n+1)*DAY>=U:
                blocked.add(k)
                continue
            target=k+(TICKET,)
            assert long.setdefault(target,(rec,n,'archive'))[:2]==(rec,n)
    return day1,long,blocked
def references(markets,rules):
    controls={}
    for r in rows(HERE/'transfer/Accounts.csv'):
        if r['period']not in SOURCES2.values()or int(r['micro'])not in TERMS:continue
        name=next(n for n,x in SOURCES2.items()if x==r['period'])
        key='full',name,int(r['micro'])
        assert controls.setdefault(key,D(r['passive']))==D(r['passive'])
    assert len(controls)==4
    for name,book in markets.items():
        for m in TERMS:
            trades,skip=once([],book,rules,D(m)/1000000,R,U,True)
            assert not sum(skip.values())
            controls['restart',name,m]=trades[0][11]
    return controls
def replay(case,planned,market,rules,passive,cache,details,usage):
    w,s,e,mode,m=case
    day1,long,blocked=cache
    base=dict(window=w,signal=s,execution=e,mode=mode,micro=m)
    start=TIMES[w]
    busy=start-1
    best=draw=gross=D(0)
    cash=peak=D(8)
    sales=wins=stops=renew=0
    earned=Counter()
    states=Counter()
    for d in range(start,U,6*H):
        stamp=v.iso(d)
        sym=planned[d][s]
        info=dict(**base,decision=stamp,symbol=sym)
        tail=''
        status='blank'
        if sym:
            if d<=busy:status='busy'
            elif d+25*H>=U:status='late'
            else:
                cap=v.terms(cash)
                lot=e,m,stamp,sym
                target=lot+(cap,)
                days=0
                try:
                    if mode=='continuation' and target in long:
                        rec,days,origin=long[target]
                        status='ok'
                        tail='exit_'+origin
                        usage[tail]+=1
                    else:
                        status,rec,origin=initial(market,rules[sym],lot,cash,day1)
                        tail='first_'+origin
                        usage[tail]+=1
                        if status=='ok' and mode=='continuation':
                            events=[]
                            rec=further(market[sym],rules[sym],D(m)/1000000,rec,U,events)
                            days=sum(ev['action']=='extend'for ev in events)
                            long[target]=(rec,days,'shared')
                            usage['extended_evaluated']+=1
                            if lot in blocked:usage['shorter_horizon_recheck']+=1
                except Absent as error:
                    raise SystemExit(('WITHHELD',case,stamp,sym,error.what,cash-error.debit))
                if status=='ok':
                    busy=v.epoch(rec[1])
                    assert rec[0]==v.iso(d+H) and d+H<=busy<=d+H+(1+days)*DAY<U
                    assert rec[2]in ('time','stop')and v.FLOOR<=rec[3]*rec[4]<rec[6]<=cap
                    extra=D(m)/1000000
                    assert rec[6]==rec[3]*rec[4]*(1+v.FEE)+extra and rec[7]==rec[3]*rec[5]*(1-v.FEE)-extra
                    assert rec[8]==rec[7]-rec[6]<=rec[9]
                    cash+=rec[8]
                    assert cash>=0
                    peak=max(peak,cash)
                    draw=max(draw,peak-cash)
                    earned[sym]+=rec[8]
                    best=max(best,rec[8])
                    gross+=rec[9]
                    stops+=rec[2]=='stop'
                    wins+=rec[8]>0
                    sales+=1
                    renew+=days
                    details['Sales'].append(dict(**info,**dict(zip(SOLD,rec,strict=True)),settled=cash,extended=days,cap=cap))
                    status='bought'
                else:assert status in ('close','open')
        details['Reviews'].append(dict(**info,status=status,used=tail))
        states[status]+=1
    assert states.total()==(U-start)//(6*H)
    assert cash==D(8)+sum(earned.values()) and sales==states['bought']
    top=max([D(0),*earned.values()])
    good=min((k for k,x in earned.items()if x==top and top>0),default='')
    ref=passive[w,e,m]
    row=dict(**base,sales=sales,cash=cash,passive=ref,no_best=cash-best,no_asset=cash-top,top=good,
         drawdown=draw,positive=wins,stops=stops,extensions=renew,gross=gross,cost=gross+8-cash,
         no_zec=cash-earned['ZEC'],missing=0,unresolved=0,refused_close=states['close'],refused_open=states['open'])
    details['Accounts'].append(row)
    return row
def runall(save,pin):
    assert hashed(X/'Cost-inputs.json')==pin and audit()==data(X/'Cost-inputs.json')
    planned={v.epoch(r['decision']):r for r in rows(X/'Picks.csv')}
    assert list(planned)==list(range(L,U,6*H))
    ku,rules,_,_=module['inputs']()
    markets={'kucoin':ku,'binance':alternative()}
    passive=references(markets,rules)
    cache=previous()
    usage=Counter()
    data_out=defaultdict(list)
    results={}
    for key in product(TIMES,SOURCES2,SOURCES2,MODES,TERMS):
        results[key]=replay(key,planned,markets[key[2]],rules,passive,cache,data_out,usage)
    tests={}
    for w,e,m in product(TIMES,SOURCES2,TERMS):
        day,cont=(results[w,e,e,mode,m]for mode in MODES)
        condition=dict(daily=cont['cash']>day['cash'],passive=cont['cash']>cont['passive'],cash=cont['cash']>8)
        if w=='full':condition.update(sales=cont['sales']>=100,best=cont['no_best']>8,coin=cont['no_asset']>8)
        tests['|'.join((w,e,str(m)))]=condition
        print(w,e,m,cont['sales'],*(round(t,5)for t in (day['cash'],cont['cash'],cont['no_best'],cont['no_asset'],cont['passive'])))
    outcome=dict(inputs=pin,tests=tests,passed=all(all(z.values())for z in tests.values()),usage=dict(usage),
     sizes={f:len(z)for f,z in data_out.items()},files={f+'.csv':keep(X/(f+'.csv'),table(z),save)for f,z in data_out.items()})
    print(keep(X/'Receipt.json',pack(outcome),save),outcome['sizes'],outcome['usage'],outcome['passed'])
if __name__=='__main__':
    op,*args=sys.argv[1:]
    if op=='seal':print(keep(X/'Cost-inputs.json',pack(audit()),True))
    elif op in ('save','verify'):runall(op=='save',*args)
    else:raise SystemExit('seal, save or verify')
