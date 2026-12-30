"""PIP-359 independent daily settlement. This stage requires a separate release."""
from collections import Counter,defaultdict
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
import json,runpy,sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
PLAN='819693394e32e5f353533e872a59458520f0894d910c050e5816bb36ce1bc1e5'
CONTROL='6cbf4b86f02b315da5ca07309f7604668a5e5f1be5b58ed8fcc8a8d23534c112'
SEAL='60d2b25ca198dc4d306ba8ad01e54e54e87cd623decb1a768a616d6c918ebc5a'
CHECK='becc34dee3fbc5de5fe1a720c8e5af7b6133328318c622ad994e99826fdc3e8c'
assert sha256((HERE/'check.py').read_bytes()).hexdigest()==CHECK
selector=runpy.run_path(str(HERE/'check.py'))
lib=selector['lib']
gate,valid,bid,MAX,MIN,DOWN,iso,Withheld,table,verified,START,END,FEEDS,NAMES,TABLES,money=(
    lib[k] for k in ('gate','valid','bid','MAX','MIN','DOWN','iso','Withheld','table','verified',
                     'START','END','FEEDS','NAMES','TABLES','money'))


def inputs(scheduled):
    receipts=json.loads(verified(HERE/'Scheduled.json',scheduled))
    def rows(name):
        return table(HERE/name,receipts['files'][name])
    choices={f:{} for f in FEEDS}
    needed=set()
    for d,r in zip(range(START['full'],END,6),rows('Schedule.csv'),strict=True):
        assert r['decision']==iso(d)
        for f in FEEDS:
            s=r[f]
            assert s in ('',*NAMES)
            choices[f][d]=s
            if s and d+25<END:
                needed.add((f,s,d-1))
                needed.update((f,s,h) for h in range(d+1,d+26))
    reviews=((f,d) for f in FEEDS for d in choices[f])
    for (f,d),r in zip(reviews,rows('Ranks.csv'),strict=True):
        assert (f,iso(d),choices[f][d])==(r['feed'],r['decision'],r['symbol'])
        assert bool(r['symbol'])==(int(r['risers'])>=4 and int(r['ties'])==1)
        assert (r['lowest']=='')==(int(r['decliners'])==0)
    data={f:{} for f in FEEDS}
    labels=((f,s,h) for f in FEEDS for s,h in sorted((s,h) for g,s,h in needed if f==g))
    for (f,s,h),r in zip(labels,rows('Hours.csv'),strict=True):
        assert (f,s,iso(h))==(r['feed'],r['symbol'],r['hour'])
        o,l,c=(F(r[k]) for k in ('open','low','close'))
        assert 0<l<=min(o,c)
        data[f][s,h]=(o,l,c)
    assert len(needed)==receipts['sizes']['Hours.csv']
    return choices,data


def controls():
    result={}
    for row in table(ROOT/'source/Accounts.csv',CONTROL):
        if row['mode']=='daily' and row['signal']==row['execution']:
            key=row['window'],row['execution'],int(row['micro'])
            assert key not in result and row['missing']==row['unresolved']=='0'
            result[key]=dict(control=F(row['cash']),passive=F(row['passive']))
    assert set(result)=={(w,f,m) for w in START for f in FEEDS for m in (0,200)}
    return result


def price(tape,r,s,d,m,cap):
    charge=F(m,10**6)
    if (s,d-1) not in tape:
        raise Withheld(d-1,'missing prior close')
    if not gate(r,tape[s,d-1][2],cap,charge):
        return 'close',None,None
    if (s,d+1) not in tape:
        raise Withheld(d+1,'missing opening')
    base=tape[s,d+1][0]
    order=gate(r,base,cap,charge)
    if not order:
        return 'open',None,None
    quantity,buy,debit=order
    assert MIN<=buy*quantity<debit<=cap
    stop=buy*F(85,100)
    for h in range(d+1,d+26):
        if (s,h) not in tape:
            raise Withheld(h,'missing holding hour',debit)
        op,low,close=tape[s,h]
        if not 0<low<=min(op,close):
            raise Withheld(h,'bad holding hour',debit)
        if h==d+25:
            reason='time'
            ref=op
        elif low<=stop:
            reason='stop'
            ref=min(stop,op)
        else:
            if not valid(r,quantity,bid(r,close)):
                raise Withheld(h,'invalid mark',debit)
            continue
        sell=bid(r,ref)
        if not valid(r,quantity,sell):
            raise Withheld(h,'invalid sale',debit)
        credit=quantity*sell*DOWN-charge
        net=credit-debit
        gross=quantity*(ref-base)
        assert (sell<=ref*DOWN<sell+r['tick'] and credit>0 and net<=gross)
        return 'ok',dict(entry=iso(d+1),exit=iso(h),reason=reason,units=quantity,buy=buy,
                         sell=sell,debit=debit,credit=credit,net=net,gross=gross,cap=cap),h
    raise Withheld(d+25,'sale missing',debit)


def settle(first,end,w,f,m,picks,rules,tape,ref,cache):
    tag=dict(window=w,feed=f,micro=m)
    cash=peak=F(8)
    draw=F(0)
    pending=None
    reviews,sales=[],[]
    reuse=Counter()
    def post(t):
        nonlocal cash,peak,draw,pending
        if pending is None or pending[0]>=t:
            return
        _,trade=pending
        cash+=trade['credit']
        trade['settled']=cash
        sales.append(trade)
        peak=max(cash,peak)
        draw=max(draw,peak-cash)
        pending=None
    for d in range(first,end,6):
        post(d)
        symbol=picks[d]
        key=dict(tag,decision=iso(d),symbol=symbol)
        if not symbol:
            state='blank'
        elif pending:
            state='busy'
        elif d+25>=end:
            state='late'
        else:
            cap=min(MAX,cash/10)
            ident=(f,iso(d),symbol,m)
            appointment=(*ident,cap,end)
            direct=price(tape,rules[symbol],symbol,d,m,cap)
            if appointment in cache:
                assert cache[appointment]==direct
                reuse['overlap_'+direct[0]]+=1
            else:
                cache[appointment]=direct
                reuse['new_'+direct[0]]+=1
            status,trade,x=cache[appointment]
            if status=='ok':
                assert trade['debit']<=cap<=cash/10 and d+1<=x<=d+25<end
                cash-=trade['debit']
                assert cash>=0
                pending=x,dict(key,**trade)
                state='bought'
            else:
                assert status in ('open','close') and trade is x is None
                state=status
        reviews.append(dict(key,status=state))
    post(end)
    assert pending is None and len(sales)==sum(r['status']=='bought' for r in reviews)
    balance=F(8)
    coin=defaultdict(F)
    last=''
    for row in sales:
        assert last<row['decision']<row['entry']<=row['exit']
        last=row['exit']
        balance+=row['net']
        assert balance==row['settled']
        coin[row['symbol']]+=row['net']
    assert cash==balance==8+sum(coin.values())
    best=max([F(0)]+[s['net'] for s in sales])
    strongest=max([F(0),*coin.values()])
    label=min(k for k in coin if coin[k]==strongest) if strongest else ''
    gross=sum((s['gross'] for s in sales),F(0))
    account=dict(tag,**ref,sales=len(sales),cash=cash,no_best=cash-best,no_asset=cash-strongest,
                 top=label,missing=0,unresolved=0,positive=sum(s['net']>0 for s in sales),
                 stops=sum(s['reason']=='stop' for s in sales),gross=gross,cost=gross+8-cash,drawdown=draw)
    assert account['cost']>=0
    return account,sales,reviews,reuse


def synthetic():
    rule={k:F(v) for k,v in dict(minimum='.001',maximum=100,step='.001',tick='.01',
                               quote_min='.1',min_funds='.1',quote_max=100).items()}
    tape={('BTC',h):(F(100),)*3 for h in range(-1,100)}
    def exercise(m,cap=MAX):
        return price(tape,rule,'BTC',0,m,cap)
    _,sale,x=exercise(0)
    assert sale['units']==F('.006') and sale['buy']==F('100.1') and sale['debit']==F('.6012006')
    assert x==25 and sale['reason']=='time' and sale['net']==F('-.0024')
    _,smaller,x=exercise(200,F('.60'))
    assert smaller['units']==F('.005') and smaller['net']==F('-.0024')
    assert exercise(0,F('.40'))==('close',None,None)
    tape['BTC',1]=(F(350),)*3
    assert exercise(0)==('open',None,None)
    tape['BTC',1]=F(100),F('85.085'),F(100)
    _,trade,h=exercise(200)
    assert h==1 and trade['reason']=='stop' and trade['sell']==F('84.99')
    tape['BTC',1]=(F(100),)*3
    tape['BTC',25]=(F(100),F(75),F(78))
    assert exercise(0)[1]==sale
    # Reset the scheduled-sale priority fixture before a later overlapping purchase.
    tape['BTC',25]=(F(100),)*3
    tape['BTC',6]=(F(80),)*3
    assert exercise(0)[1]['sell']==F('79.92')
    picks={d:'BTC' if d in (0,6,12,42,72) else '' for d in range(0,90,6)}
    def invoke(cache):
        return settle(0,90,'test','kucoin',0,picks,dict(BTC=rule),tape,
                      dict(control=F(8),passive=F(8)),cache)
    cache={}
    a,s,v,n=invoke(cache)
    assert a['sales']==3 and a['stops']==1 and n=={'new_ok':3}
    assert a['cash']==a['no_asset']==a['no_best']
    assert [r['status'] for r in v if r['symbol']]==['bought','busy','bought','bought','late']
    b,t,w,m=invoke(cache)
    assert (b,t,w)==(a,s,v) and m=={'overlap_ok':3}
    del tape['BTC',4]
    try:
        invoke({})
    except Withheld as e:
        assert e.debit==F('.6012006')
    else:
        raise AssertionError('Missing mark accepted')
    print('Daily gates, lower cap, stop gap, timing, missing debit and overlap checks passed.')


def freeze(create):
    assert selector['freeze'](PLAN,False)==SEAL
    return selector['report']('Arithmetic.json',dict(selection=SEAL,check=CHECK,
        code=sha256(Path(__file__).read_bytes()).hexdigest(),control=CONTROL,fields=TABLES),create)


def released(create,sealed,scheduled,lead):
    assert freeze(False)==sealed
    verified(HERE.parent/'Freeze.json',lead)
    picks,data=inputs(scheduled)
    benchmark=controls()
    raw=lib['sealed']('teams/quantity_hold/Rules.json')
    assert set(raw)==set(NAMES)
    rules={s:{k:F(x) for k,x in r.items()} for s,r in raw.items()}
    results={name:[] for name in TABLES}
    cache={}
    counts=Counter()
    passed=[]
    for w,start in START.items():
        for f in FEEDS:
            for m in (0,200):
                ref=benchmark[w,f,m]
                a,s,v,n=settle(start,END,w,f,m,picks[f],rules,data[f],ref,cache)
                results['Accounts'].append(a)
                results['Sales'].extend(s)
                results['Reviews'].extend(v)
                counts.update(n)
                if a['cash']>max(8,ref['control'],ref['passive']) and (
                    w!='full' or len(s)>=100 and min(a['no_best'],a['no_asset'])>8):
                    passed.append((w,f,m))
                print(w,f,m,len(s),money(a['cash']),money(a['cash']-ref['control']),'ZEC',
                      money(sum((r['net'] for r in s if r['symbol']=='ZEC'),F(0))),dict(n))
    assert len(results['Accounts'])==8 and len(results['Reviews'])==9744
    assert sum(n for k,n in counts.items() if k.endswith('_ok'))==len(results['Sales'])
    assert sum(n for k,n in counts.items() if not k.startswith('overlap_'))==len(cache)
    files={k+'.csv':selector['export'](k+'.csv',r,TABLES[k],create) for k,r in results.items()}
    sizes={k+'.csv':len(r) for k,r in results.items()}
    doc=dict(files=files,sizes=sizes,inputs=dict(arithmetic=sealed,scheduled=scheduled,lead=lead),
             reuse=counts,passed=passed,usage='Historical only. Overlapping start dates.')
    print('Receipt.json',selector['report']('Receipt.json',doc,create),'qualifying',passed)


if __name__=='__main__':
    if not (__debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
            and sys.version_info[:2]==(3,12)):
        raise SystemExit('Use Python 3.12 -B -I -S')
    action,*args=sys.argv[1:]
    assert action in ('test','seal','score','verify')
    synthetic()
    if action=='seal':
        print('Arithmetic.json',freeze(True))
    elif action!='test':
        try:
            released(action=='score',*args)
        except Withheld as e:
            selector['save']('Withheld-account.txt',(str(e)+'\n').encode('ascii'),True)
            raise
