"""PIP-403. Rebuild the earlier selection and reprice a single delayed clock."""
from collections import Counter,defaultdict
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
from pathlib import Path
import csv,json,runpy,sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
OLD=ROOT/'ideas/round47'
PLAN='15f38d96dee957f4b878a78446c3dcf5bd43df5e9002d84743064dbda9299060'
RELEASE='c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c'
SCORER='224519db22c4bba2026377aba5d45925c4d893e80b91060f3410b2633d8089f4'
SCHEDULED='e3603085741fa791becc9ff3507369d03ce579e4da192f2ee5dc112fb8a16ba2'
CHOICES='a6f95f569a17602519bd9ffe4b01dce407a70d57da38c93bf716b7fa827691e7'
RANKS='4a0fc7a83252a6465d63b45d6e79cbfe911d28c5d20cdd2d043b45857f0c8355'
HOURS='75538133b6b2a8f9986de16a277a78515bcd4b953b930fc5f29aedfbd4334b57'
PROGRAM=OLD/'critic/check.py'
assert sha256(PROGRAM.read_bytes()).hexdigest()==SCORER
old=runpy.run_path(str(PROGRAM))
lib=old['lib']
verified,START,END,NAMES,FEEDS,iso,Withheld,money,table,gate,bid,valid,MAX,MIN,DOWN=(
    lib[k] for k in ('verified','START','END','NAMES','FEEDS','iso','Withheld','money','table',
                     'gate','bid','valid','MAX','MIN','DOWN'))
SLOTS=old['SLOTS']
TABLES=old['TABLES']
CONTROL=old['prior']['CONTROL']


def save(name,raw,create):
    file=HERE/name
    if create and not file.exists():
        with file.open('xb') as f:
            f.write(raw)
    assert file.read_bytes()==raw,name
    return sha256(raw).hexdigest()


def report(name,data,create):
    return save(name,(json.dumps(data,indent=2)+'\n').encode('ascii'),create)


def export(name,rows,columns,create):
    buf=StringIO(newline='')
    out=csv.DictWriter(buf,fieldnames=columns,lineterminator='\n')
    out.writeheader()
    for row in rows:
        assert set(row)==set(columns)
        out.writerow({k:money(v) for k,v in row.items()})
    pin=save(name,buf.getvalue().encode('ascii'),create)
    print(name,len(rows),pin)
    return pin


def seal(create):
    verified(HERE.parent/'Plan.md',PLAN)
    release=json.loads(verified(OLD/'Release.json',RELEASE))
    assert (release['schedule'],release['ranks'])==(CHOICES,RANKS)
    files=json.loads(verified(OLD/'critic/Scheduled.json',SCHEDULED))['files']
    assert files=={'Choices.csv':CHOICES,'Ranks.csv':RANKS,'Hours.csv':HOURS}
    doc=dict(plan=PLAN,program=sha256(Path(__file__).read_bytes()).hexdigest(),
             prior_release=RELEASE,selection=SCORER,scheduled=SCHEDULED,files=files,
             pins=lib['PINS'],control=CONTROL,starts=START,end=END,fields=TABLES,fees=[0,200],
             warmup=168,gate=-1,entry=2,expiry=26)
    return report('Frozen.json',doc,create)


def labels(picks,end):
    wanted=set()
    for d,s in picks.items():
        if s and d+26<end:
            wanted.add((s,d-1))
            wanted.update((s,t) for t in range(d+2,d+27))
    return wanted


def coverage(frozen):
    # Reconstruct every original diagnostic and compare with both sealed schedules.
    choices=table(OLD/'breadth/Choices.csv',CHOICES)
    compare={d:r for d,r in zip(SLOTS,choices,strict=True)}
    ranks=iter(table(OLD/'breadth/Ranks.csv',RANKS))
    picks,existing=old['read_schedule'](SCHEDULED)
    counts={}
    additions=[]
    for feed in FEEDS:
        data={}
        closes={}
        for name,raw in lib['prices'](feed):
            lib['Market'](raw)
            assert name not in data
            closes[name]={h:F(row[3]) for h,row in raw.items()}
            data[name]=raw
            del raw
        for d in SLOTS:
            detail=old['choose'](closes,d)
            expected=dict(feed=feed,decision=iso(d),**{k:str(v) for k,v in detail.items()})
            assert expected==next(ranks),(feed,d)
            assert compare[d]['decision']==iso(d) and compare[d][feed]==picks[feed][d]==detail['winner']
        del closes
        wanted=labels(picks[feed],END)
        reused=0
        for s,t in sorted(wanted):
            opening,_,low,close=data[s][t]
            if (s,t) in existing[feed]:
                assert existing[feed][s,t]==tuple(map(F,(opening,low,close)))
                reused+=1
            else:
                additions.append(dict(feed=feed,symbol=s,hour=iso(t),open=format(opening,'f'),
                                      low=format(low,'f'),close=format(close,'f')))
        del data
        counts[feed]=dict(decisions=len(picks[feed]),nominations=sum(map(bool,picks[feed].values())),
                         in_scope=sum(bool(s) and d+26<END for d,s in picks[feed].items()),
                         hours=len(wanted),reused=reused,additional=len(wanted)-reused)
    assert next(ranks,None) is None and len(additions)==sum(x['additional'] for x in counts.values())
    verified(ROOT/'source/Accounts.csv',CONTROL)
    delta=export('Delta.csv',additions,old['HOURS'],True)
    doc=dict(frozen=frozen,choices=CHOICES,ranks=RANKS,source=HOURS,delta=delta,
             control=CONTROL,diagnostic_rows=2*len(SLOTS),counts=counts)
    print('Coverage.json',report('Coverage.json',doc,True),counts)


def tapes(frozen,pin):
    doc=json.loads(verified(HERE/'Coverage.json',pin))
    assert doc['frozen']==frozen and doc['source']==HOURS and doc['control']==CONTROL
    assert doc['choices']==CHOICES and doc['ranks']==RANKS and doc['diagnostic_rows']==2*len(SLOTS)
    picks,existing=old['read_schedule'](SCHEDULED)
    delta=iter(table(HERE/'Delta.csv',doc['delta']))
    needed={f:{} for f in FEEDS}
    for f in FEEDS:
        for s,h in sorted(labels(picks[f],END)):
            if (s,h) in existing[f]:
                value=existing[f][s,h]
            else:
                r=next(delta)
                assert (f,s,iso(h))==(r['feed'],r['symbol'],r['hour'])
                value=tuple(F(r[k]) for k in ('open','low','close'))
            assert 0<value[1]<=min(value[0],value[2])
            needed[f][s,h]=value
        assert len(needed[f])==doc['counts'][f]['hours']
    assert next(delta,None) is None
    return picks,needed


def quote(book,s,h,debit=F(0)):
    row=book.get((s,h))
    if not row or not 0<row[1]<=min(row[0],row[2]):
        raise Withheld(h,'missing or invalid hour '+s,debit)
    return row


def value(book,r,s,d,fee,cap):
    if not gate(r,quote(book,s,d-1)[2],cap,fee):
        return 'close',None,None
    e=d+2
    ref=quote(book,s,e)[0]
    lot=gate(r,ref,cap,fee)
    if lot is None:
        return 'open',None,None
    units,buy,debit=lot
    assert MIN<=units*buy<debit<=cap
    assert debit==units*buy*F(1001,1000)+fee and debit+buy*r['step']*F(1001,1000)>cap
    stop=buy*F(85,100)
    for h in range(e,e+25):
        opening,low,close=quote(book,s,h,debit)
        if h==e+24:
            reason='time'
            raw=opening
        elif low<=stop:
            reason='stop'
            raw=min(stop,opening)
        else:
            if not valid(r,units,bid(r,close)):
                raise Withheld(h,'invalid mark',debit)
            continue
        sell=bid(r,raw)
        if not valid(r,units,sell):
            raise Withheld(h,'invalid sale',debit)
        credit=units*sell*DOWN-fee
        net=credit-debit
        gross=units*(raw-ref)
        assert sell<=raw*DOWN<sell+r['tick'] and credit>0 and net<=gross
        return 'bought',dict(entry=iso(e),exit=iso(h),reason=reason,units=units,buy=buy,sell=sell,
                             debit=debit,credit=credit,net=net,gross=gross,cap=cap),h
    raise Withheld(e+24,'unsettled purchase',debit)


def account(w,f,m,first,end,picks,book,rules,ref,cache):
    tag=dict(window=w,feed=f,micro=m)
    cash=peak=F(8)
    draw=F(0)
    trades=[]
    reviews=[]
    pending=None
    reuse=Counter()
    def settle(t):
        nonlocal pending,cash,peak,draw
        if pending is not None and pending[0]<t:
            _,order=pending
            cash+=order['credit']
            order['settled']=cash
            trades.append(order)
            peak=max(peak,cash)
            draw=max(draw,peak-cash)
            pending=None
    for d in range(first,end,6):
        settle(d)
        s=picks[d]
        key=dict(tag,decision=iso(d),symbol=s)
        if not s:
            state='blank'
        elif pending is not None:
            state='busy'
        elif d+26>=end:
            state='late'
        else:
            cap=min(MAX,cash/10)
            identity=f,m,d,s,cap,d+2,d+26,end
            if identity in cache:
                state,order,x=cache[identity]
                reuse['repeated_'+state]+=1
            else:
                state,order,x=value(book,rules[s],s,d,F(m,10**6),cap)
                cache[identity]=state,order,x
                reuse['first_'+state]+=1
            if state=='bought':
                assert order['debit']<=cap<=cash/10 and d+2<=x<=d+26<end
                cash-=order['debit']
                assert cash>=0
                pending=x,dict(key,**order)
            else:
                assert state in ('close','open') and order is x is None
        reviews.append(dict(key,status=state))
    settle(end)
    assert pending is None and len(trades)==sum(r['status']=='bought' for r in reviews)
    sums=defaultdict(F)
    balance=F(8)
    last=''
    for t in trades:
        assert last<t['decision']<t['entry']<=t['exit']
        last=t['exit']
        assert t['cap']==min(MAX,balance/10)
        balance+=t['net']
        sums[t['symbol']]+=t['net']
        assert balance==t['settled']
    assert cash==balance==8+sum(sums.values())
    best=max([F(0)]+[t['net'] for t in trades])
    top=max([F(0),*sums.values()])
    label=min(s for s in sums if sums[s]==top) if top else ''
    gross=sum((r['gross'] for r in trades),F(0))
    assert gross+8>=cash
    summary=dict(tag,sales=len(trades),cash=cash,no_best=cash-best,no_asset=cash-top,
                 top=label,missing=0,unresolved=0,positive=sum(t['net']>0 for t in trades),
                 stops=sum(t['reason']=='stop' for t in trades),gross=gross,cost=gross+8-cash,
                 drawdown=draw,**ref)
    return summary,trades,reviews,reuse


def score(create,frozen,coverage_pin,lead):
    verified(HERE.parent/'Freeze.json',lead)
    picks,books=tapes(frozen,coverage_pin)
    controls=old['prior']['controls']()
    raw=lib['sealed']('teams/quantity_hold/Rules.json')
    assert set(raw)==set(NAMES)
    rules={s:{k:F(v) for k,v in r.items()} for s,r in raw.items()}
    output={k:[] for k in TABLES}
    cache={}
    reused=Counter()
    passed=[]
    for w,start in START.items():
        months=sorted({iso(t)[:7] for t in range(start,END,6)})
        assert len(months)==(16 if w=='full' else 4)
        for f in FEEDS:
            for m in (0,200):
                ref=controls[w,f,m]
                a,s,v,counts=account(w,f,m,start,END,picks[f],books[f],rules,ref,cache)
                best,by_month=old['remove_month'](s,a['cash'],months)
                output['Accounts'].append(a)
                output['Sales'].extend(s)
                output['Reviews'].extend(v)
                output['BestMonth'].append(dict(window=w,feed=f,micro=m,**best))
                output['Months'].extend(dict(window=w,feed=f,micro=m,**r) for r in by_month)
                reused.update(counts)
                if a['cash']>max(8,ref['control'],ref['passive']) and (
                    w!='full' or len(s)>=100 and min(a['no_best'],a['no_asset'])>8):
                    passed.append((w,f,m))
                print(w,f,m,len(s),money(a['cash']),money(a['cash']-ref['control']),'ZEC',
                      money(sum((r['net'] for r in s if r['symbol']=='ZEC'),F(0))),
                      best['month'],money(best['no_month']),dict(counts))
    assert len(output['Accounts'])==len(output['BestMonth'])==8 and len(output['Reviews'])==9744
    assert len(output['Months'])==80 and len(cache)==sum(n for k,n in reused.items() if k.startswith('first_'))
    files={k+'.csv':export(k+'.csv',v,TABLES[k],create) for k,v in output.items()}
    sizes={k+'.csv':len(v) for k,v in output.items()}
    doc=dict(files=files,sizes=sizes,inputs=dict(frozen=frozen,coverage=coverage_pin,lead=lead),
             reuse=reused,passed=passed,usage='Historical two-hour delay. Restart dates overlap.')
    print('Receipt.json',report('Receipt.json',doc,create),'qualifying',passed)


def synthetic():
    rule={k:F(v) for k,v in dict(minimum='.001',maximum=100,step='.001',tick='.01',
                               quote_min='.1',min_funds='.1',quote_max=100).items()}
    def bar(o=100,l=100,c=100):
        return F(o),F(l),F(c)
    only=labels({0:'BTC'},27)
    assert len(only)==26 and ('BTC',-1) in only and ('BTC',0) not in only and ('BTC',1) not in only
    assert ('BTC',26) in only and not labels({0:'BTC'},26)
    def example(changes=None,m=0,cap=MAX):
        data={k:bar() for k in only}
        for h,vals in (changes or {}).items():
            if vals is None:
                del data['BTC',h]
            else:
                data['BTC',h]=vals
        return value(data,rule,'BTC',0,F(m,10**6),cap)
    state,lot,x=example()
    assert state=='bought' and x==26 and lot['entry']==iso(2)
    assert lot['debit']==F('.6012006') and lot['net']==F('-.0024')
    assert lot['units']==F('.006') and lot['buy']==F('100.10')
    assert example({0:bar(350,70,350),1:bar(350,70,350)})==example()
    assert example({-1:bar(350,350,350),2:None})[0]=='close'
    assert example({2:bar(350,350,350)})[0]=='open'
    assert example({2:bar(120,120,120)})[1]['units']==F('.005')
    assert example(m=200)[1]['net']==F('-.0028')
    assert example(cap=F('.60'))[1]['units']==F('.005')
    for t in (2,6,24,25):
        _,sale,h=example({t:bar(100,'85.085',100),t+1:None})
        assert t==h and sale['reason']=='stop' and sale['sell']==F('84.99')
    assert example({25:bar(80,75,75)})[1]['sell']==F('79.92')
    assert example({26:bar(100,70,75)})==example()
    for t in (-1,2,3,25,26):
        try:
            example({t:None})
        except Withheld as e:
            assert e.debit==(lot['debit'] if t>2 else 0)
        else:
            raise AssertionError('Missing required hour accepted')
    end=80
    picks={h:('BTC' if h in (0,6,12,42,54,72) else '') for h in range(0,end,6)}
    tape={k:bar() for k in labels(picks,end)}
    tape['BTC',6]=bar(100,80,100)
    def exercise(cache):
        return account('test','kucoin',0,0,end,picks,tape,dict(BTC=rule),dict(passive=8,control=8),cache)
    cache={}
    a,s,v,n=exercise(cache)
    assert [r['status'] for r in v if r['symbol']]==['bought','busy','bought','bought','busy','late']
    assert a['sales']==3 and a['stops']==1 and n=={'first_bought':3}
    assert exercise(cache)==(a,s,v,{'repeated_bought':3})
    print('Original close, D and D+1 exclusion, D+2 resize, D+26 expiry, stop gaps, sale occupancy, missing marks and overlap passed')


if __name__=='__main__':
    if not (__debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
            and sys.version_info[:2]==(3,12)):
        raise SystemExit('Use Python 3.12 -B -I -S')
    action,*args=sys.argv[1:]
    assert action in ('test','seal','coverage','score','verify')
    synthetic()
    old['synthetic']()
    if action=='seal':
        print('Frozen.json',seal(True))
    elif action!='test':
        assert seal(False)==args[0]
        try:
            if action=='coverage':
                coverage(*args)
            else:
                score(action=='score',*args)
        except Withheld as e:
            save('Withheld.txt',(str(e)+'\n').encode('ascii'),True)
            raise
