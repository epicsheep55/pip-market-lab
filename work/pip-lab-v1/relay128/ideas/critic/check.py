"""PIP-440. Verify PIP-388 nominations and precommit the 24 or 72 hour exit clock."""
from collections import Counter,defaultdict
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
from pathlib import Path
import csv,json,runpy,sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]/'progress50'
OLD=ROOT/'ideas/round47'
PLAN='2f119085be8247023607919b927adcd4301deb439901a97d8360056c38d910a6'
RELEASE='c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c'
SCORER='224519db22c4bba2026377aba5d45925c4d893e80b91060f3410b2633d8089f4'
SCHEDULED='e3603085741fa791becc9ff3507369d03ce579e4da192f2ee5dc112fb8a16ba2'
CHOICES='a6f95f569a17602519bd9ffe4b01dce407a70d57da38c93bf716b7fa827691e7'
RANKS='4a0fc7a83252a6465d63b45d6e79cbfe911d28c5d20cdd2d043b45857f0c8355'
HOURS='75538133b6b2a8f9986de16a277a78515bcd4b953b930fc5f29aedfbd4334b57'
R59='09f63cce64821517ecc59f7d1270107cc8d2c279e23c6274203647d68d0feed3'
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


LONG=ROOT/'ideas/round59/critic'
OLDH='655acc0a573aa9814b18744f826cc1b268361eb7f1263b323d695debab304b08'
OLDCOV='1f14858073f75aa39cbcada900e50a47360bbd1b09d9809ca11ab2b69a7a6364'
FIELDS='feed decision symbol rising hours'.split()


def seal(create):
    verified(HERE.parent/'Plan.md',PLAN)
    release=json.loads(verified(OLD/'Release.json',RELEASE))
    assert (release['schedule'],release['ranks'])==(CHOICES,RANKS)
    files=json.loads(verified(OLD/'critic/Scheduled.json',SCHEDULED))['files']
    assert files=={'Choices.csv':CHOICES,'Ranks.csv':RANKS,'Hours.csv':HOURS}
    verified(LONG.parent/'Release.json',R59)
    three=json.loads(verified(LONG/'Coverage.json',OLDCOV))
    assert (three['choices'],three['ranks'],three['source'],three['hours'])==(CHOICES,RANKS,HOURS,OLDH)
    doc=dict(plan=PLAN,program=sha256(Path(__file__).read_bytes()).hexdigest(),
             prior_release=RELEASE,three_day_release=R59,selection=SCORER,scheduled=SCHEDULED,files=files,
             long_coverage=OLDCOV,long_hours=OLDH,rules=lib['PINS']['teams/quantity_hold/Rules.json'],
             control=CONTROL,starts=START,end=END,fields=TABLES,fees=[0,200],warmup=168,gate=-1,
             entry=1,expiry={'unanimous':73,'other_nominee':25},stored=old['HOURS'],schedule=FIELDS)
    return report('Frozen.json',doc,create)


def horizon(symbol,rising):
    assert 0<=rising<=7 and symbol in ('',*NAMES)
    return (72 if rising==7 else 24) if symbol else ''


def derive(row):
    breadth=int(row['rising'])
    weak=int(row['down_hours'])
    scores={s:int(row[s]) for s in NAMES}
    assert 0<=weak<=24 and 0<=min(scores.values())<=max(scores.values())<=weak
    assert sum(scores.values())<=3*weak
    high=max(scores.values())
    tie={s for s in NAMES if scores[s]==high}
    assert (high,len(tie))==(int(row['maximum']),int(row['ties']))
    nominee=next(iter(tie)) if high and len(tie)==1 and breadth>=4 else ''
    assert nominee==row['winner']
    return nominee,breadth,horizon(nominee,breadth)


def schedule():
    # Only PIP-388's sealed, closed-hour summaries enter the branch.
    # Rebuild the winner from the seven integers, then check the nominations.
    original=dict(zip(SLOTS,table(OLD/'critic/Choices.csv',CHOICES),strict=True))
    archived=table(OLD/'critic/Ranks.csv',RANKS)
    keys=((f,d) for f in FEEDS for d in SLOTS)
    rows=[]
    picks={f:{} for f in FEEDS}
    for (f,d),r in zip(keys,archived,strict=True):
        assert (f,iso(d))==(r['feed'],r['decision'])
        symbol,rising,duration=derive(r)
        assert original[d]['decision']==iso(d) and original[d][f]==symbol
        picks[f][d]=symbol,duration
        rows.append(dict(feed=f,decision=iso(d),symbol=symbol,rising=rising,hours=duration))
    assert len(rows)==3896
    for f in FEEDS:
        for first in START.values():
            assert {length for d,(s,length) in picks[f].items() if s and d>=first}=={24,72}
    return rows,picks


def labels(picks,end):
    wanted=set()
    for d,(s,length) in picks.items():
        if s and d+1+length<end:
            wanted.add((s,d-1))
            wanted.update((s,t) for t in range(d+1,d+2+length))
    return wanted


def coverage(frozen):
    rows,picks=schedule()
    schedule_pin=export('Schedule.csv',rows,FIELDS,True)
    counts={}
    keys=[]
    for f in FEEDS:
        wanted=sorted(labels(picks[f],END))
        keys.extend((f,s,iso(t)) for s,t in wanted)
        counts[f]=dict(decisions=len(picks[f]),nominations=sum(bool(s) for s,h in picks[f].values()),
                       in_scope=sum(bool(s) and d+1+h<END for d,(s,h) in picks[f].items()),hours=len(wanted))
        for label,start in START.items():
            counts[f][label]=dict(Counter(str(h or 'blank') for d,(s,h) in picks[f].items() if d>=start))
    target=set(keys)
    assert len(target)==len(keys)
    saved={}
    overlap=Counter()
    for path,pin in [(OLD/'critic/Hours.csv',HOURS),(LONG/'Hours.csv',OLDH)]:
        seen=set()
        for row in table(path,pin):
            key=(row['feed'],row['symbol'],row['hour'])
            if key not in target:
                continue
            assert key not in seen
            seen.add(key)
            if key in saved:
                assert saved[key]==row
                overlap['both']+=1
            else:
                overlap['first24' if pin==HOURS else 'extra72']+=1
                saved[key]=row
    if target!=saved.keys():
        key=min(target-saved.keys())
        raise Withheld(lib['hour'](key[2]),'missing hour '+key[0]+' '+key[1])
    digest=export('Hours.csv',[saved[key] for key in keys],old['HOURS'],True)
    doc=dict(frozen=frozen,choices=CHOICES,ranks=RANKS,schedule=schedule_pin,source=HOURS,
             source72=OLDH,hours=digest,control=CONTROL,diagnostic_rows=len(rows),counts=counts,
             overlap=dict(overlap))
    pin=report('Coverage.json',doc,True)
    del saved,target,keys,seen
    assert tapes(frozen,pin)[0]==picks
    print('Coverage.json',pin,counts,dict(overlap))


def tapes(frozen,pin):
    doc=json.loads(verified(HERE/'Coverage.json',pin))
    assert doc['frozen']==frozen and doc['source']==HOURS and doc['source72']==OLDH and doc['control']==CONTROL
    assert doc['choices']==CHOICES and doc['ranks']==RANKS and doc['diagnostic_rows']==2*len(SLOTS)
    rows,picks=schedule()
    export('Schedule.csv',rows,FIELDS,False)
    verified(HERE/'Schedule.csv',doc['schedule'])
    source=iter(table(HERE/'Hours.csv',doc['hours']))
    needed={f:{} for f in FEEDS}
    for f in FEEDS:
        for s,h in sorted(labels(picks[f],END)):
            r=next(source)
            assert (f,s,iso(h))==(r['feed'],r['symbol'],r['hour'])
            value=tuple(F(r[k]) for k in ('open','low','close'))
            assert 0<value[1]<=min(value[0],value[2])
            needed[f][s,h]=value
        assert len(needed[f])==doc['counts'][f]['hours']
        for d,(s,length) in picks[f].items():
            if s and d+1+length<END:
                assert (s,d-1) in needed[f]
                assert all((s,x) in needed[f] for x in range(d+1,d+2+length))
    assert next(source,None) is None
    return picks,needed


def quote(book,s,h,debit=F(0)):
    row=book.get((s,h))
    if not row or not 0<row[1]<=min(row[0],row[2]):
        raise Withheld(h,'missing or invalid hour '+s,debit)
    return row


def value(book,r,s,d,fee,cap,H):
    assert H in (24,72)
    if not gate(r,quote(book,s,d-1)[2],cap,fee):
        return 'close',None,None
    e=d+1
    ref=quote(book,s,e)[0]
    lot=gate(r,ref,cap,fee)
    if lot is None:
        return 'open',None,None
    units,buy,debit=lot
    assert MIN<=units*buy<debit<=cap
    assert debit==units*buy*F(1001,1000)+fee and debit+buy*r['step']*F(1001,1000)>cap
    stop=buy*F(85,100)
    for h in range(e,e+H+1):
        opening,low,close=quote(book,s,h,debit)
        if h==e+H:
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
    raise Withheld(e+H,'unsettled purchase',debit)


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
        s,H=picks[d]
        key=dict(tag,decision=iso(d),symbol=s)
        if not s:
            state='blank'
        elif pending is not None:
            state='busy'
        elif d+1+H>=end:
            state='late'
        else:
            cap=min(MAX,cash/10)
            identity=f,m,d,s,cap,d+1,d+1+H,end
            if identity in cache:
                state,order,x=cache[identity]
                assert (state,order,x)==value(book,rules[s],s,d,F(m,10**6),cap,H)
                reuse['repeated_'+state]+=1
            else:
                state,order,x=value(book,rules[s],s,d,F(m,10**6),cap,H)
                cache[identity]=state,order,x
                reuse['first_'+state]+=1
            if state=='bought':
                assert order['debit']<=cap<=cash/10 and d+1<=x<=d+1+H<end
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
             reuse=reused,passed=passed,usage='Unanimous rise selects 72h for the entire lot. Other nominees use 24h. Restart dates overlap.')
    print('Receipt.json',report('Receipt.json',doc,create),'qualifying',passed)


def synthetic():
    for k in range(8):
        assert horizon('',k)==''
        for s in NAMES:
            r=dict.fromkeys(NAMES,0)
            r.update(rising=k,down_hours=1,maximum=1,ties=1,winner=s if k>=4 else '')
            r[s]=1
            assert derive(r)==(r['winner'],k,('' if k<4 else 24 if k<7 else 72))
            r[next(i for i in NAMES if i!=s)]=1
            r.update(ties=2,winner='')
            assert derive(r)==('',k,'')
    tiny={k:F(v) for k,v in dict(minimum='.001',maximum=100,step='.001',tick='.01',
                               quote_min='.1',min_funds='.1',quote_max=100).items()}
    def bar(o=100,l=100,c=100):
        return F(o),F(l),F(c)
    for H in (24,72):
        only=labels({0:('BTC',H)},H+2)
        assert only=={('BTC',t) for t in [-1,*range(1,H+2)]}
        assert not labels({0:('BTC',H)},H+1) and not labels({0:('','')},H+2)
        def example(changes=None,m=0,cap=MAX):
            data={k:bar() for k in only}
            for h,vals in (changes or {}).items():
                if vals is None:
                    del data['BTC',h]
                else:
                    data['BTC',h]=vals
            return value(data,tiny,'BTC',0,F(m,10**6),cap,H)
        status,lot,x=example()
        assert status=='bought' and x==H+1 and lot['entry']==iso(1)
        assert lot['debit']==F('.6012006') and lot['net']==F('-.0024')
        assert lot['units']==F('.006') and lot['buy']==F('100.10')
        assert example({0:bar(350,70,350),H+2:bar(350,70,350)})==example()
        assert example({-1:bar(100,100,350),1:None})[0]=='close'
        assert example({1:bar(350,350,350)})[0]=='open'
        assert example({1:bar(120,120,120)})[1]['units']==F('.005')
        assert example(m=200)[1]['net']==F('-.0028')
        assert example(cap=F('.60'))[1]['units']==F('.005')
        for t in range(1,H+1):
            _,sale,h=example({t:bar(100,'85.085',100),t+1:None})
            assert t==h and sale['reason']=='stop' and sale['sell']==F('84.99')
        assert example({H:bar(80,75,75)})[1]['sell']==F('79.92')
        assert example({H:bar(100,'85.0850000000000001',100)})==example()
        assert example({H+1:bar(100,70,75)})==example()
        assert example({H+1:bar(80,70,75)})[1]['reason']=='time'
        for t in (-1,*range(1,H+2)):
            try:
                example({t:None})
            except Withheld as e:
                assert e.debit==(lot['debit'] if t>1 else 0)
            else:
                raise AssertionError('Missing required hour accepted')
        for t,obs,cause in [(H,bar(100,100,20000),'invalid mark'),
                            (12,bar(0,0,100),'invalid hour'),
                            (H+1,bar('.01','.01','.01'),'invalid sale')]:
            try:
                example({t:obs})
            except Withheld as e:
                assert e.debit==lot['debit'] and cause in str(e)
            else:
                raise AssertionError('Invalid post-debit evidence accepted')
    # A sale during a review occupies it. Busy never resets the duration.
    # At 90, a 72-hour lot reaches the exclusive end and cannot downgrade.
    end=163
    terms={0:72,6:24,12:72,36:24,84:24,90:72,96:24,108:72,126:24,156:24}
    choices={d:('BTC',terms[d]) if d in terms else ('','') for d in range(0,end,6)}
    book={k:bar() for k in labels(choices,end)}
    book['BTC',6]=bar(100,80,100)
    def exercise(cache):
        return account('test','kucoin',0,0,end,choices,book,dict(BTC=tiny),dict(passive=8,control=8),cache)
    cache={}
    a,s,v,n=exercise(cache)
    assert [r['status'] for r in v if r['symbol']]==[
        'bought','busy','bought','busy','busy','late','bought','busy','bought','late']
    assert [r['exit'] for r in s]==[iso(t) for t in (6,85,121,151)]
    assert a['sales']==4 and a['stops']==1 and n=={'first_bought':4}
    assert all(r['status']=='blank' for r in v if not r['symbol'])
    assert exercise(cache)==(a,s,v,{'repeated_bought':4})
    print('Unanimity, all mixed-review priorities, exact 24 and 72 hour stops, busy, marks and late refusals passed')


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
