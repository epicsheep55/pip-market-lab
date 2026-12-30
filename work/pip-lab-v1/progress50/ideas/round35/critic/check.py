"""PIP-351 independent input audit and exact event ledger. Synthetic test reads no market data."""
from collections import Counter,defaultdict
from datetime import datetime,UTC
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
from io import StringIO
import csv,json,runpy,sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
R25=ROOT/'ideas/round25/critic/check.py'
PREV='32b99786e4cd71670de07eb42bf6cc2de9db7fa1fb1e3706818f1c358e3be892'
assert sha256(R25.read_bytes()).hexdigest()==PREV
lib=runpy.run_path(str(R25))
START,END,FEEDS,NAMES,MAX,MIN,DOWN=(lib[k] for k in ('START','END','FEEDS','NAMES','MAX','MIN','DOWN'))
iso,money,verified,table,Withheld=(lib[k] for k in ('iso','money','verified','table','Withheld'))
gate,valid,bid=(lib[k] for k in ('gate','valid','bid'))
PICKS='25300349d5f50a91ab4ef2e4db39c98424e913425439aa3331cd031a665ed993'
CONTROLS='6cbf4b86f02b315da5ca07309f7604668a5e5f1be5b58ed8fcc8a8d23534c112'
OFFERS='058810009ddc34bb5390eafcdfae873d9b79ba578a3566567a8ccb5b1f22f03e'
TERMS='9b59f2594d601525fcf53face2855a880f8b5b3f823ca1fdea61daff40dcfd42'
TABLES=dict(lib['TABLES'],Assessments='window feed micro decision symbol status close estimate'.split())
PLAN='db41eb07bb98961b8c495f9df7e834b2f15f871f6d47cdd0a67b79103bdea164'
HOURS=HERE.parent/'breadth/Hours.csv'
BREADTH='e70f01e5fe2ae451524efd756e7df23950c1f18e7efc499d4631e5481a0ef15c'


def clock(stamp):
    t=datetime.fromisoformat(stamp)
    h,r=divmod(int(t.timestamp()),3600)
    assert t.tzinfo==UTC and not r and iso(h)==stamp
    return h


def save(name,raw,create):
    path=HERE/name
    if create and not path.exists():
        with path.open('xb') as f:
            f.write(raw)
    assert path.read_bytes()==raw,name
    return sha256(raw).hexdigest()


def report(name,data,create):
    return save(name,(json.dumps(data,indent=2)+'\n').encode('ascii'),create)


def export(name,rows,create):
    buf=StringIO(newline='')
    out=csv.DictWriter(buf,fieldnames=TABLES[name],lineterminator='\n')
    out.writeheader()
    for row in rows:
        assert set(row)==set(TABLES[name])
        out.writerow({k:money(v) for k,v in row.items()})
    pin=save(name+'.csv',buf.getvalue().encode('ascii'),create)
    print(name,len(rows),pin)
    return pin


def references():
    raw=lib['sealed']('teams/quantity_hold/Rules.json')
    assert set(raw)==set(NAMES)
    rules={s:{k:F(v) for k,v in terms.items()} for s,terms in raw.items()}
    original={f:{} for f in FEEDS}
    slots=range(START['full'],END,6)
    for d,r in zip(slots,table(ROOT/'source/Picks.csv',PICKS),strict=True):
        assert r['decision']==iso(d)
        for f in FEEDS:
            assert r[f] in ('',*NAMES)
            original[f][d]=r[f]
    prices=ROOT/'robustness/round29'
    proof=json.loads(verified(prices/'Prices.json',TERMS))
    assert proof['table']==OFFERS and F(proof['cap'])==MAX
    assert proof['missing']==proof['unresolved']==0
    offers={}
    expected=set()
    for r in table(prices/'Opportunities.csv',OFFERS):
        f,m,d,s=r['feed'],int(r['micro']),clock(r['decision']),r['symbol']
        assert s and original[f][d]==s and d+25<END and (f,m,d) not in offers
        status=r['status']
        if status=='ok':
            assert r['entry']==iso(d+1)
            order=tuple(F(r[k]) for k in ['units','buy','debit'])
            expected.update((f,s,t) for t in range(d+1,d+26))
        else:
            assert status in ('open','close') and all(not r[k] for k in ('entry','units','buy','debit'))
            order=None
        offers[f,m,d]=(s,status,order)
    assert set(offers)=={(f,m,d) for f in FEEDS for m in (0,200) for d,s in original[f].items() if s and d+25<END}
    assert len(offers)==proof['size'] and Counter(x[1] for x in offers.values())==proof['statuses']
    return original,rules,offers,expected


def controls():
    result={}
    for row in table(ROOT/'source/Accounts.csv',CONTROLS):
        if row['mode']=='daily' and row['execution']==row['signal']:
            key=row['window'],row['execution'],int(row['micro'])
            assert key not in result and row['missing']==row['unresolved']=='0'
            result[key]=dict(control=F(row['cash']),passive=F(row['passive']))
    assert set(result)=={(w,f,m) for w in START for f in FEEDS for m in (0,200)}
    return result


def hours(expected,hourpin):
    metadata=json.loads(verified(HOURS.parent/'Receipt.json',BREADTH))
    assert metadata['files']['Hours.csv']==hourpin and metadata['rows']==len(expected)
    assert metadata['duplicates']==metadata['missing']==0
    for f in FEEDS:
        info=metadata['feeds'][f]
        assert info['emitted']==info['unique']==sum(k[0]==f for k in expected)
        assert info['by_symbol']==Counter(s for feed,s,t in expected if feed==f)
    tape=table(HOURS,hourpin)
    assert tape.fieldnames=='feed symbol hour open low close'.split()
    records={}
    for key,r in zip(sorted(expected),tape,strict=True):
        assert (r['feed'],r['symbol'],clock(r['hour']))==key
        o,l,c=(F(r[k]) for k in ('open','low','close'))
        assert 0<l<=min(o,c)
        records[key]=(o,l,c)
    return records


def audit(create,seal,hourpin):
    # No exit or cash result enters this audit of the frozen archive.
    _,rules,offers,required=references()
    tape=hours(required,hourpin)
    counts=Counter()
    for feed in FEEDS:
        for name,raw in lib['prices'](feed):
            book=lib['Market'](raw)
            for (f,s,t),values in tape.items():
                if (f,s)!=(feed,name):
                    continue
                o,_,l,c=book.get(t)
                assert values==(o,l,c),(feed,name,iso(t))
                counts['hours']+=1
            for (f,m,d),(s,status,order) in offers.items():
                if (f,s)!=(feed,name):
                    continue
                fee=F(m,10**6)
                old=gate(rules[s],book.get(d-1)[3],MAX,fee)
                now=gate(rules[s],book.get(d+1)[0],MAX,fee) if old else None
                assert status==('close' if old is None else 'open' if now is None else 'ok')
                assert now==order,(f,s,iso(d),m)
                counts[status]+=1
            del book,raw
    assert counts['hours']==len(required) and sum(counts.values())==len(required)+len(offers)
    assert json.loads(verified(HOURS.parent/'Receipt.json',BREADTH))['statuses']=={k:v for k,v in counts.items() if k!='hours'}
    receipt=dict(seal=seal,raw=lib['PINS'],hours=hourpin,breadth=BREADTH,offers=OFFERS,checks=counts)
    print('Coverage.json',report('Coverage.json',receipt,create),dict(counts))


def sale(tape,feed,symbol,d,order,r,fee):
    """Observe only completed bars. At D+7 assess the prior close before seeing that hour."""
    qty,buy,debit=order
    threshold=buy*F(85,100)
    deadline=d+25
    test=dict(status='stopped',close='',estimate='')
    for t in range(d+1,d+26):
        if t==d+7:
            # The final completed holding hour started at D+6.
            estimate=qty*mark*DOWN-fee
            test=dict(status='request' if estimate<debit else 'keep',close=close,estimate=estimate)
            if test['status']=='request':
                deadline=d+8
        bar=tape.get((feed,symbol,t))
        if not bar:
            raise Withheld(t,'missing hour',debit)
        opening,low,close=bar
        if not 0<low<=min(opening,close):
            raise Withheld(t,'invalid hour',debit)
        if t==d+1:
            original=opening
            assert gate(r,opening,MAX,fee)==order
        if t==deadline:
            source=opening
            reason='early' if t==d+8 else 'time'
        elif low<=threshold:
            source=min(opening,threshold)
            reason='stop'
        else:
            mark=bid(r,close)
            if not valid(r,qty,mark):
                raise Withheld(t,'invalid hourly mark',debit)
            continue
        sell=bid(r,source)
        if not valid(r,qty,sell):
            raise Withheld(t,'invalid sale',debit)
        credit=qty*sell*DOWN-fee
        net=credit-debit
        gross=qty*(source-original)
        assert credit>0 and net<=gross and sell<=source*DOWN<sell+r['tick']
        assert (test['status']=='stopped')==(t<=d+6)
        return dict(entry=iso(d+1),exit=iso(t),reason=reason,units=qty,buy=buy,sell=sell,
                    debit=debit,credit=credit,net=net,gross=gross,cap=MAX),test,t
    raise Withheld(d+25,'unresolved sale',debit)


def account(window,feed,micro,first,end,picks,offers,rules,tape,comparison):
    tag=dict(window=window,feed=feed,micro=micro)
    balance=peak=F(8)
    draw=F(0)
    pending=None
    sales,reviews,assessments=[],[],[]
    def release(t):
        nonlocal pending,balance,draw,peak
        if pending and pending[0]<t:
            _,trade=pending
            balance+=trade['credit']
            trade['settled']=balance
            sales.append(trade)
            peak=max(peak,balance)
            draw=max(draw,peak-balance)
            pending=None

    for d in range(first,end,6):
        release(d)
        symbol=picks[d]
        key=dict(tag,decision=iso(d),symbol=symbol)
        if not symbol:
            status='blank'
        elif pending:
            status='busy'
        elif d+25>=end:
            status='late'
        else:
            if min(MAX,balance/10)!=MAX:
                raise Withheld(d,'requires smaller cap')
            if (feed,micro,d) not in offers:
                raise Withheld(d,'missing opportunity')
            name,status,order=offers[feed,micro,d]
            assert name==symbol
            if status=='ok':
                debit=order[2]
                assert MIN<=debit<=MAX<=balance/10
                balance-=debit
                assert balance>=0
                trade,ask,x=sale(tape,feed,symbol,d,order,rules[symbol],F(micro,10**6))
                assert d+1<=x<=d+25<end
                pending=x,dict(key,**trade)
                assessments.append(dict(key,**ask))
                status='bought'
            else:
                assert order is None and status in ('open','close')
        reviews.append(dict(key,status=status))
    release(end)
    assert pending is None and len(sales)==len(assessments)==sum(r['status']=='bought' for r in reviews)
    running=F(8)
    previous=first-1
    coin=defaultdict(F)
    for row in sales:
        assert previous<clock(row['decision'])
        previous=clock(row['exit'])
        running+=row['net']
        assert row['settled']==running
        coin[row['symbol']]+=row['net']
    assert running==balance
    best=max([F(0)]+[r['net'] for r in sales])
    top=max([F(0),*coin.values()])
    name=min(s for s in coin if coin[s]==top) if top else ''
    gross=sum((r['gross'] for r in sales),F(0))
    assert gross>=balance-8
    summary=dict(tag,**comparison,sales=len(sales),cash=balance,no_best=balance-best,
                 no_asset=balance-top,top=name,missing=0,unresolved=0,
                 positive=sum(r['net']>0 for r in sales),stops=sum(r['reason']=='stop' for r in sales),
                 gross=gross,cost=gross+8-balance,drawdown=draw)
    return summary,sales,reviews,assessments


def reconcile(sales):
    # Only after all eight ledgers have settled, verify the unchanged exits.
    by_key=defaultdict(list)
    for trade in sales:
        key=trade['feed'],trade['micro'],trade['decision'],trade['symbol']
        by_key[key].append(trade)
    unchanged=0
    for row in table(ROOT/'robustness/round29/Opportunities.csv',OFFERS):
        key=row['feed'],int(row['micro']),row['decision'],row['symbol']
        for trade in by_key.pop(key,[]):
            assert row['status']=='ok'
            if trade['reason']=='early':
                assert clock(row['exit'])>=clock(trade['exit'])
                continue
            for col in ('entry','exit','reason'):
                assert trade[col]==row[col],(key,col)
            for col in 'units buy sell debit credit net gross'.split():
                assert trade[col]==F(row[col]),(key,col)
                trade[col]=F(row[col])
            unchanged+=1
    assert not by_key and unchanged==sum(r['reason']!='early' for r in sales)
    return unchanged


def run(create,seal,coverage,lead):
    verified(HERE.parent/'Freeze.json',lead)
    checked=json.loads(verified(HERE/'Coverage.json',coverage))
    assert checked['seal']==seal and checked['raw']==lib['PINS'] and checked['offers']==OFFERS
    original,rules,offers,required=references()
    tape=hours(required,checked['hours'])
    assert len(tape)==checked['checks']['hours']
    known=controls()
    results={k:[] for k in TABLES}
    passed=[]
    for w,first in START.items():
        for f in FEEDS:
            for m in (0,200):
                ref=known[w,f,m]
                a,s,v,b=account(w,f,m,first,END,original[f],offers,rules,tape,ref)
                results['Accounts'].append(a)
                results['Sales'].extend(s)
                results['Reviews'].extend(v)
                results['Assessments'].extend(b)
                if (a['cash']>max(8,ref['control'],ref['passive']) and
                    (w!='full' or a['sales']>=100 and min(a['no_best'],a['no_asset'])>8)):
                    passed.append((w,f,m))
                print(w,f,m,len(s),money(a['cash']),money(a['cash']-ref['control']),
                      dict(Counter(r['reason'] for r in s)),dict(Counter(r['status'] for r in b)))
    assert len(results['Accounts'])==8 and len(results['Reviews'])==9744
    unchanged=reconcile(results['Sales'])
    files={name+'.csv':export(name,rows,create) for name,rows in results.items()}
    sizes={name+'.csv':len(rows) for name,rows in results.items()}
    doc=dict(files=files,sizes=sizes,inputs=dict(seal=seal,coverage=coverage,lead=lead),
             unchanged=unchanged,passed=passed,usage='Offline hypothetical cash accounts with overlapping dates')
    print('Receipt.json',report('Receipt.json',doc,create),'passed',passed)


def synthetic():
    rule={k:F(v) for k,v in dict(minimum='.001',maximum=100,step='.001',tick='.01',
                              quote_min='.1',min_funds='.1',quote_max=100).items()}
    def bar(o=100,l=100,c=100):
        return F(o),F(l),F(c)
    def case(changes=None,m=0):
        tape={('kucoin','BTC',t):bar() for t in range(1,26)}
        for h,v in (changes or {}).items():
            tape['kucoin','BTC',h]=v
        fee=F(m,10**6)
        lot=gate(rule,tape['kucoin','BTC',1][0],MAX,fee)
        return sale(tape,'kucoin','BTC',0,lot,rule,fee)
    trade,ask,t=case()
    assert ask==dict(status='request',close=F(100),estimate=F('.5988006'))
    assert t==8 and trade['reason']=='early' and trade['net']==F('-.0024')
    assert trade['credit']==ask['estimate'] and trade['debit']==F('.6012006')
    trade,ask,t=case({7:bar(120,100,120),8:bar(110,70,75),9:None})
    assert t==8 and trade['reason']=='early' and trade['sell']==F('109.89') and ask['close']==100
    trade,ask,t=case({7:bar(80,70,80),8:None})
    assert t==7 and trade['reason']=='stop' and trade['sell']==F('79.92') and ask['status']=='request'
    for stop in range(1,7):
        trade,ask,t=case({stop:bar(100,'85.085',100),stop+1:None})
        assert t==stop and trade['reason']=='stop' and trade['sell']==F('84.99')
        assert ask==dict(status='stopped',close='',estimate='')
    tie={1:bar('99.8','99.8',100),6:bar(100,100,'100.21')}
    trade,ask,t=case(tie)
    assert ask['status']=='keep' and ask['estimate']==trade['debit'] and t==25
    trade,ask,t=case(tie,200)
    assert t==8 and trade['reason']=='early' and ask['estimate']==trade['debit']-F('.0004')
    trade,ask,t=case({6:bar(100,100,101),7:bar(100,96,96),8:bar(100,80,90)})
    assert t==8 and ask['status']=='keep' and trade['reason']=='stop'
    trade,ask,t=case({6:bar(100,100,101),25:bar(100,70,90)})
    assert t==25 and trade['reason']=='time' and trade['sell']==F('99.9')
    for h in (2,6,7,8):
        try:
            case({h:None})
        except Withheld as exc:
            assert exc.debit==F('.6012006')
        else:
            raise AssertionError('hour omitted')
    for h in (9,24,25):
        try:
            case({6:bar(100,100,101),h:None})
        except Withheld as exc:
            assert exc.debit==F('.6012006')
        else:
            raise AssertionError('ordinary hold skipped a required hour')
    names={d:'BTC' if d in (0,6,12,24,30,36,48,54) else '' for d in range(0,72,6)}
    tape={('kucoin','BTC',t):bar() for t in range(1,72)}
    tape['kucoin','BTC',6]=bar(100,80,100)
    lot=gate(rule,F(100),MAX,F(0))
    offers={('kucoin',0,d):('BTC','ok',lot) for d in (0,12,36)}
    for d,why in ((24,'close'),(30,'open')):
        offers['kucoin',0,d]=('BTC',why,None)
    def ledger():
        return account('full','kucoin',0,0,72,names,offers,{'BTC':rule},tape,dict(control=8,passive=8))
    a,s,v,b=ledger()
    assert [r['status'] for r in v if r['symbol']]==['bought','busy','bought','close','open','bought','late','late']
    assert [row['status'] for row in b]==['stopped','request','request']
    assert a['sales']==3 and a['stops']==1 and a['no_asset']==a['cash']==a['no_best']
    assert a['cash']==8+sum(r['credit']-r['debit'] for r in s)
    del offers['kucoin',0,12]
    try:
        ledger()
    except Withheld:
        pass
    else:
        raise AssertionError('missing entry accepted')
    print('Synthetic timing, strict threshold, extra charges, priority, gaps and account state tests passed')


def freeze(create):
    verified(HERE.parent/'Plan.md',PLAN)
    doc=dict(plan=PLAN,program=sha256(Path(__file__).read_bytes()).hexdigest(),loader=PREV,
             raw=lib['PINS'],picks=PICKS,terms=TERMS,offers=OFFERS,controls=CONTROLS,breadth=BREADTH,fields=TABLES,
             cases=[[w,f,m] for w in START for f in FEEDS for m in (0,200)])
    return report('Frozen.json',doc,create)


if __name__=='__main__':
    if not (__debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
            and sys.version_info[:2]==(3,12)):
        raise SystemExit('Use Python 3.12 -B -I -S')
    action,*args=sys.argv[1:]
    assert action in ('test','seal','audit','score','verify')
    synthetic()
    if action=='seal':
        print('Frozen.json',freeze(True))
    elif action!='test':
        assert freeze(False)==args[0]
        try:
            if action=='audit':
                audit(True,*args)
            else:
                run(action=='score',*args)
        except Withheld as exc:
            save('Withheld.txt',(str(exc)+'\n').encode('ascii'),True)
            raise
