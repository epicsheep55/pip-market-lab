"""PIP-377. Independent price coverage, chronology and cash reconciliation."""
from collections import Counter,defaultdict
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
from pathlib import Path
import csv,json,runpy,sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
LOADER=ROOT/'ideas/round25/critic/check.py'
CODE='32b99786e4cd71670de07eb42bf6cc2de9db7fa1fb1e3706818f1c358e3be892'
PICKS='25300349d5f50a91ab4ef2e4db39c98424e913425439aa3331cd031a665ed993'
CONTROL='6cbf4b86f02b315da5ca07309f7604668a5e5f1be5b58ed8fcc8a8d23534c112'
assert sha256(LOADER.read_bytes()).hexdigest()==CODE
lib=runpy.run_path(str(LOADER))
verified,START,END,NAMES,FEEDS,iso,Withheld,money,table,gate,bid,valid,MAX,MIN,DOWN=(
    lib[k] for k in ('verified','START','END','NAMES','FEEDS','iso','Withheld','money','table',
                     'gate','bid','valid','MAX','MIN','DOWN'))
SLOTS=range(START['full'],END,6)
assert len(SLOTS)==1948 and SLOTS[-488:]==range(START['restart'],END,6)
HOURS='feed symbol hour open low close'.split()
TABLES=dict(lib['TABLES'],Renewals='window feed micro decision symbol review fresh cap status'.split())
CHECKS='window feed micro sales daily_sales debit daily_debit gross cost daily_cost cash daily_cash passive no_best no_asset top clear cash_pass daily_pass passive_pass volume_pass count_down debit_down cost_down best_pass asset_pass passed'.split()


def save(name,raw,create):
    path=HERE/name
    if create and not path.exists():
        with path.open('xb') as f:
            f.write(raw)
    assert path.read_bytes()==raw,name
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


def original():
    picks={f:{} for f in FEEDS}
    for d,r in zip(SLOTS,table(ROOT/'source/Picks.csv',PICKS),strict=True):
        assert r['decision']==iso(d)
        for f in FEEDS:
            assert r[f] in ('',*NAMES)
            picks[f][d]=r[f]
    return picks


def required(picks):
    for f in FEEDS:
        by_name={s:set() for s in NAMES}
        for d,s in picks[f].items():
            if s and d+25<END:
                by_name[s].add(d-1)
                last=d+49 if d+49<END and picks[f][d+18]==s else d+25
                by_name[s].update(range(d+1,last+1))
        for s in NAMES:
            yield f,s,sorted(by_name[s])


def audit(seal):
    picks=original()
    counts=Counter()
    rows=[]
    requests=iter(required(picks))
    for f in FEEDS:
        for s,raw in lib['prices'](f):
            lib['Market'](raw)
            feed,name,labels=next(requests)
            assert (f,s)==(feed,name)
            for h in labels:
                op,_,low,cl=raw[h]
                rows.append(dict(feed=f,symbol=s,hour=iso(h),open=format(op,'f'),
                                 low=format(low,'f'),close=format(cl,'f')))
            counts[f]+=len(labels)
            del raw
    assert next(requests,None) is None
    pin=export('Hours.csv',rows,HOURS,True)
    doc=dict(seal=seal,hours=pin,counts=counts,picks=PICKS)
    print('Coverage.json',report('Coverage.json',doc,True),dict(counts))


def load_hours(picks,seal,receipt):
    meta=json.loads(verified(HERE/'Coverage.json',receipt))
    assert meta['seal']==seal and meta['picks']==PICKS
    tapes={f:{} for f in FEEDS}
    labels=((f,s,t) for f,s,seq in required(picks) for t in seq)
    for (f,s,t),r in zip(labels,table(HERE/'Hours.csv',meta['hours']),strict=True):
        assert (r['feed'],r['symbol'],r['hour'])==(f,s,iso(t))
        op,low,close=(F(r[k]) for k in ('open','low','close'))
        assert 0<low<=min(op,close) and (s,t) not in tapes[f]
        tapes[f][s,t]=op,low,close
    assert {f:len(t) for f,t in tapes.items()}==meta['counts']
    return tapes


def controls():
    metadata=lib['sealed']('progress50/source/Receipt.json')
    assert metadata['files']['Accounts.csv']==CONTROL
    result={}
    baseline={}
    for row in table(ROOT/'source/Accounts.csv',CONTROL):
        if row['mode']=='daily' and row['signal']==row['execution']:
            key=row['window'],row['execution'],int(row['micro'])
            assert key not in result and row['missing']==row['unresolved']=='0'
            assert F(row['cash'])==8+F(row['gross'])-F(row['cost'])
            result[key]=dict(control=F(row['cash']),passive=F(row['passive']))
            baseline[key]=dict(sales=int(row['sales']),cost=F(row['cost']),debit=F(0))
    assert set(result)=={(w,f,m) for w in START for f in FEEDS for m in (0,200)}
    totals=Counter()
    costs=defaultdict(F)
    cash={k:F(8) for k in result}
    prior={}
    for row in table(ROOT/'source/Sales.csv',metadata['files']['Sales.csv']):
        if row['mode']!='daily' or row['signal']!=row['execution']:
            continue
        key=row['window'],row['execution'],int(row['micro'])
        assert key in result and prior.get(key,'')<row['decision']<row['entry']<=row['exit']
        prior[key]=row['exit']
        debit,credit,net,gross=(F(row[k]) for k in ('debit','credit','net','gross'))
        assert net==credit-debit<=gross and MIN<=debit<=min(MAX,cash[key]/10)
        cash[key]+=net
        assert cash[key]==F(row['settled'])
        baseline[key]['debit']+=debit
        totals[key]+=1
        costs[key]+=gross-net
    for key,ref in result.items():
        assert totals[key]==baseline[key]['sales'] and costs[key]==baseline[key]['cost']
        assert cash[key]==ref['control']
    return result,baseline


def adjudicate(a,s,baseline):
    full=a['window']=='full'
    debit=sum((r['debit'] for r in s),F(0))
    assert a['cost']==sum((r['gross']-r['net'] for r in s),F(0))
    assert a['cash']==8+sum((r['net'] for r in s),F(0))
    assert a['no_best']==a['cash']-max([F(0)]+[r['net'] for r in s])
    gains={name:sum((r['net'] for r in s if r['symbol']==name),F(0)) for name in NAMES}
    assert a['no_asset']==a['cash']-max([F(0),*gains.values()])
    assert a['top']==(min(gains,key=lambda k:(-gains[k],k)) if max(gains.values())>0 else '')
    tests=dict(clear=not a['missing'] and not a['unresolved'],cash_pass=a['cash']>8,
               daily_pass=a['cash']>a['control'],passive_pass=a['cash']>a['passive'])
    more=dict(volume_pass=len(s)>=100,count_down=len(s)<baseline['sales'],debit_down=debit<baseline['debit'],
              cost_down=a['cost']<baseline['cost'],best_pass=a['no_best']>8,asset_pass=a['no_asset']>8)
    passed=all(tests.values()) and (not full or all(more.values()))
    row={k:a[k] for k in ('window','feed','micro','sales','gross','cost','cash','passive','no_best','no_asset','top')}
    row.update(daily_sales=baseline['sales'],debit=debit,daily_debit=baseline['debit'],
               daily_cost=baseline['cost'],daily_cash=a['control'],passed=int(passed))
    row.update({k:int(v) for k,v in tests.items()})
    row.update({k:int(v) if full else '' for k,v in more.items()})
    return row


def quote(tape,s,h,debit=F(0)):
    bar=tape.get((s,h))
    if not bar or not 0<bar[1]<=min(bar[0],bar[2]):
        raise Withheld(h,'missing or invalid '+s+' hour',debit)
    return bar


def test_order(r,tape,s,d,cap,fee,debit=F(0)):
    if not gate(r,quote(tape,s,d-1,debit)[2],cap,fee):
        return 'close',None
    candidate=gate(r,quote(tape,s,d+1,debit)[0],cap,fee)
    if not candidate:
        return 'open',None
    return 'ok',candidate


def renewal(r,tape,s,d,end,cap,fee,debit,fresh):
    if d+49>=end:
        return 'late'
    if fresh!=s:
        return 'different'
    status,_=test_order(r,tape,s,d+18,cap,fee,debit)
    return 'extended' if status=='ok' else status


def exit_lot(r,tape,s,d,end,order,fee,free,picks):
    q,buy,debit=order
    threshold=buy*F(85,100)
    cap=min(MAX,free/10)
    deadline=d+25
    status='stopped'
    raw_entry=quote(tape,s,d+1,debit)[0]
    assert deadline<end and free>=0 and gate(r,raw_entry,min(MAX,(free+debit)/10),fee)==order
    for h in range(d+1,d+50):
        if h==d+24:
            # At D+24 use only the earlier D+18 nomination and D+17/D+19 sizing.
            # The waiting hour's opening, low and close are still unavailable.
            status=renewal(r,tape,s,d,end,cap,fee,debit,picks[d+18])
            if status=='extended':
                deadline=d+49
        op,low,close=quote(tape,s,h,debit)
        if h==deadline:
            source,reason=op,'time'
        elif low<=threshold:
            source,reason=min(op,threshold),'stop'
        else:
            if not valid(r,q,bid(r,close)):
                raise Withheld(h,'invalid mark',debit)
            continue
        sell=bid(r,source)
        if not valid(r,q,sell):
            raise Withheld(h,'invalid sale',debit)
        credit=q*sell*DOWN-fee
        net=credit-debit
        gross=q*(source-raw_entry)
        assert 0<credit and net<=gross and sell<=source*DOWN<sell+r['tick']
        assert (status=='stopped')==(h<d+24)
        assert h<end and (h<=d+25 or status=='extended')
        trade=dict(entry=iso(d+1),exit=iso(h),reason=reason,units=q,buy=buy,sell=sell,
                   debit=debit,credit=credit,net=net,gross=gross)
        # Earlier exits receive the D+18 label as reporting metadata only.
        note=dict(review=iso(d+24),fresh=picks[d+18],cap=cap,status=status)
        return trade,note,h
    raise Withheld(d+49,'missing sale',debit)


def account(w,f,m,start,end,picks,tape,rules,comparison):
    tag=dict(window=w,feed=f,micro=m)
    fee=F(m,10**6)
    cash=peak=F(8)
    draw=F(0)
    pending=None
    sales,reviews,renewals=[],[],[]
    def post(t):
        nonlocal cash,peak,draw,pending
        if pending and pending[0]<t:
            _,trade=pending
            cash+=trade['credit']
            trade['settled']=cash
            sales.append(trade)
            peak=max(cash,peak)
            draw=max(draw,peak-cash)
            pending=None
    for d in range(start,end,6):
        post(d)
        s=picks[d]
        key=dict(tag,decision=iso(d),symbol=s)
        if not s:
            state='blank'
        elif pending:
            state='busy'
        elif d+25>=end:
            state='late'
        else:
            cap=min(MAX,cash/10)
            state,order=test_order(rules[s],tape,s,d,cap,fee)
            if state=='ok':
                q,buy,debit=order
                assert MIN<=q*buy<debit<=cap<=cash/10
                cash-=debit
                assert cash>=0
                trade,review,x=exit_lot(rules[s],tape,s,d,end,order,fee,cash,picks)
                pending=x,dict(key,cap=cap,**trade)
                renewals.append(dict(key,**review))
                state='bought'
        reviews.append(dict(key,status=state))
    post(end)
    assert pending is None and len(sales)==len(renewals)==sum(r['status']=='bought' for r in reviews)
    balance=F(8)
    coin=defaultdict(F)
    last=''
    for row,note in zip(sales,renewals,strict=True):
        assert last<row['decision']<row['entry']<=row['exit']
        assert note['decision']==row['decision'] and note['cap']==min(MAX,(balance-row['debit'])/10)
        last=row['exit']
        balance+=row['net']
        assert balance==row['settled']
        coin[row['symbol']]+=row['net']
    assert cash==balance==8+sum(coin.values())
    best=max([F(0)]+[s['net'] for s in sales])
    strongest=max([F(0),*coin.values()])
    label=min(k for k in coin if coin[k]==strongest) if strongest else ''
    gross=sum((s['gross'] for s in sales),F(0))
    summary=dict(tag,**comparison,sales=len(sales),cash=cash,no_best=cash-best,no_asset=cash-strongest,
                 top=label,missing=0,unresolved=0,positive=sum(s['net']>0 for s in sales),
                 stops=sum(s['reason']=='stop' for s in sales),gross=gross,cost=gross+8-cash,drawdown=draw)
    assert summary['cost']>=0
    return summary,sales,reviews,renewals


def funded(create,seal,coverage,lead):
    verified(HERE.parent/'Freeze.json',lead)
    picks=original()
    tapes=load_hours(picks,seal,coverage)
    previous,baseline=controls()
    raw=lib['sealed']('teams/quantity_hold/Rules.json')
    assert set(raw)==set(NAMES)
    rules={s:{k:F(v) for k,v in values.items()} for s,values in raw.items()}
    results={name:[] for name in TABLES}
    passed=[]
    checks=[]
    for w,start in START.items():
        for f in FEEDS:
            for m in (0,200):
                ref=previous[w,f,m]
                a,s,v,b=account(w,f,m,start,END,picks[f],tapes[f],rules,ref)
                results['Accounts'].append(a)
                results['Sales'].extend(s)
                results['Reviews'].extend(v)
                results['Renewals'].extend(b)
                check=adjudicate(a,s,baseline[w,f,m])
                checks.append(check)
                if check['passed']:
                    passed.append((w,f,m))
                print(w,f,m,len(s),money(a['cash']),money(a['cash']-ref['control']),
                    dict(Counter(r['status'] for r in b)))
    assert len(results['Accounts'])==8 and len(results['Reviews'])==9744
    files={k+'.csv':export(k+'.csv',r,TABLES[k],create) for k,r in results.items()}
    sizes={k+'.csv':len(r) for k,r in results.items()}
    files['Checks.csv']=export('Checks.csv',checks,CHECKS,create)
    sizes['Checks.csv']=len(checks)
    doc=dict(files=files,sizes=sizes,inputs=dict(seal=seal,coverage=coverage,lead=lead),
             passed=passed,tests=CHECKS[16:],usage='Offline simulation only. Overlapping dates.')
    print('Receipt.json',report('Receipt.json',doc,create),'qualifying',passed)


def synthetic():
    rule={k:F(v) for k,v in dict(minimum='.001',maximum=100,step='.001',tick='.01',
                               quote_min='.1',min_funds='.1',quote_max=100).items()}
    def bar(o=100,l=100,c=100):
        return F(o),F(l),F(c)
    def fixture(changes=None,fresh='BTC',later='',end=96,m=0,initial=F(8)):
        tape={('BTC',h):bar() for h in range(-1,96)}
        for h,vals in (changes or {}).items():
            if vals is None:
                del tape['BTC',h]
            else:
                tape['BTC',h]=vals
        fee=F(m,10**6)
        order=gate(rule,F(100),min(MAX,initial/10),fee)
        picks={18:fresh,24:later}
        return exit_lot(rule,tape,'BTC',0,end,order,fee,initial-order[2],picks)
    daily,note,h=fixture(fresh='ETH',later='BTC')
    assert h==25 and daily['reason']=='time' and note['status']=='different' and daily['net']==F('-.0024')
    held,note,h=fixture()
    assert h==49 and note['status']=='extended' and held['net']==daily['net']
    assert held['debit']==daily['debit'] and held['units']==daily['units']==F('.006')
    assert fixture(later='SOL')==fixture(later='BTC')==fixture()
    assert fixture(end=49)[1]['status']=='late' and fixture(end=50)[2]==49
    assert fixture({17:bar(350,100,350)})[1]['status']=='close'
    assert fixture({19:bar(350,100,100)})[1]['status']=='open'
    assert fixture({17:bar(120,100,120),19:bar(120,100,120)})[0]['units']==held['units']
    assert fixture({19:bar(120,100,120)},m=200)[0]['net']==F('-.0028')
    assert fixture({25:bar(100,70,90)},fresh='')[2]==25
    assert fixture({25:bar(100,70,90)},fresh='')[0]['reason']=='time'
    for h in (1,17,18,19,23,24,25,48):
        trade,note,t=fixture({h:bar(100,'85.085',100),h+1:None})
        assert t==h and trade['reason']=='stop' and trade['sell']==F('84.99')
        assert note['status']==('stopped' if h<24 else 'extended')
    trade,note,h=fixture({25:bar(80,70,80)})
    assert trade['reason']=='stop' and trade['sell']==F('79.92') and h==25
    assert fixture({49:bar(100,50,60)})[0]==held
    for h in (17,19,23,24,25,48,49):
        try:
            fixture({h:None})
        except Withheld as e:
            assert e.debit==daily['debit']
        else:
            raise AssertionError('Missing hour accepted')
    # Reducing cash by the entry debit makes the hypothetical repeat fail.
    trade,note,h=fixture({17:bar(300,100,300)},initial=F('6.2'))
    assert note['cap']==(F('6.2')-daily['debit'])/10 and note['status']=='close'
    assert fixture({17:bar(300,100,300)})[1]['status']=='extended'
    class NarrowTape(dict):
        def get(self,key):
            assert key in (('BTC',17),('BTC',19))
            return super().get(key)
    limited=NarrowTape({('BTC',h):bar() for h in (17,19)})
    assert renewal(rule,limited,'BTC',0,50,MAX,F(0),daily['debit'],'BTC')=='extended'
    assert renewal(rule,{},'BTC',0,49,MAX,F(0),daily['debit'],'BTC')=='late'
    assert renewal(rule,{},'BTC',0,50,MAX,F(0),daily['debit'],'')=='different'
    # A future opening, close or decline may affect the sale but never the request.
    for later in ('','SOL','BTC'):
        for change in ({24:bar(90,70,90)},{25:bar(110,100,100)},{49:bar(130,120,130)}):
            assert fixture(change,later=later)[1]==fixture()[1]
    tape={('BTC',h):bar() for h in range(-1,96)}
    picks={t:('BTC' if t in (0,18,24,30,48,54,72,84) else '') for t in range(0,96,6)}
    a,s,v,b=account('test','kucoin',0,0,96,picks,tape,{'BTC':rule},dict(control=8,passive=8))
    assert [x['status'] for x in v if x['symbol']]==['bought','busy','busy','busy','busy','bought','busy','late']
    assert [x['status'] for x in b]==['extended','late']
    assert a['sales']==2 and a['cash']==8-F('.0048')
    base=dict(sales=3,cost=F('.01'),debit=F('1.8'))
    verdict=adjudicate(dict(a,window='full'),s,base)
    assert not verdict['passed'] and not verdict['volume_pass'] and verdict['cost_down']
    assert verdict['debit_down'] and verdict['count_down'] and not verdict['cash_pass']
    assert adjudicate(dict(a,window='restart'),s,base)['debit_down']==''
    lots=[dict(debit=F('.5'),symbol='BTC' if i%2 else 'ETH',gross=F('.015'),net=F('.01')) for i in range(100)]
    mock=dict(a,window='full',sales=100,top='BTC',gross=F('1.5'),cash=F(9),cost=F('.5'),
              no_best=F('8.99'),no_asset=F('8.5'))
    proper=dict(sales=101,cost=F('.51'),debit=F(51))
    assert adjudicate(mock,lots,proper)['passed']
    for k,v in (('sales',100),('cost',F('.5')),('debit',F(50))):
        assert not adjudicate(mock,lots,dict(proper,**{k:v}))['passed']
    tape['BTC',24]=bar(100,75,100)
    a,s,v,b=account('test','kucoin',0,0,96,picks,tape,{'BTC':rule},dict(control=8,passive=8))
    assert b[0]['status']=='extended' and s[0]['reason']=='stop' and s[0]['exit']==iso(24)
    assert v[4]['status']=='busy' and v[5]['status']=='bought'
    print('D+18 only, sizing, caps, fixed basis, time and gap priorities, deadlines, missing marks and chronology passed')


def freeze(plan,create):
    verified(HERE.parent/'Plan.md',plan)
    doc=dict(plan=plan,program=sha256(Path(__file__).read_bytes()).hexdigest(),loader=CODE,
             pins=lib['PINS'],picks=PICKS,control=CONTROL,starts=START,end=END,
             fields=[HOURS,TABLES,CHECKS],fees=[0,200],warmup=168)
    return report('Frozen.json',doc,create)


if __name__=='__main__':
    if not (__debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
            and sys.version_info[:2]==(3,12)):
        raise SystemExit('Use Python 3.12 -B -I -S')
    action,*args=sys.argv[1:]
    assert action in ('test','seal','coverage','score','verify')
    synthetic()
    if action=='seal':
        print('Frozen.json',freeze(args[0],True))
    elif action!='test':
        assert freeze(args[0],False)==args[1]
        try:
            if action=='coverage':
                audit(args[1])
            else:
                funded(action=='score',*args[1:])
        except Withheld as e:
            save('Withheld.txt',(str(e)+'\n').encode('ascii'),True)
            raise
