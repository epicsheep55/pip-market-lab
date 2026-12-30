"""PIP-343. Exact account and timing audit for the frozen independent schedule."""
from collections import Counter, defaultdict
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
from pathlib import Path
import csv
import json
import runpy
import sys

HERE = Path(__file__).resolve().parent
SELECTOR = 'd7b4f9b1fa6c1b00dd869669677182e620a9be76586de1bbc80bd969aeb5e97e'
FROZEN = 'a40e651139cddde237bf903412c8113d74fa446243016e800cc1ee423c17ce4f'
SCHEDULED = '197a73509727c2d83067ee5654fc4b3b143d04f112d885c29ee5c88be81851b9'
CONTROLS = '6cbf4b86f02b315da5ca07309f7604668a5e5f1be5b58ed8fcc8a8d23534c112'
RECEIPT = '74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9'
RULES = '92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e'
LEAD = '9d1b1eab1644da15a9179488523e1cd24c36bb5926c7c09c896a0884de767182'
assert sha256((HERE/'check.py').read_bytes()).hexdigest() == SELECTOR
S = runpy.run_path(str(HERE/'check.py'))
iso,clock,verified,fmt,amount = (S[k] for k in ('iso','clock','verified','fmt','amount'))
ROOT,START,END,FEEDS = (S[k] for k in ('ROOT','START','END','FEEDS'))
CAP,UP,DOWN = F('.62'), F('1.001'), F('.999')
ACCOUNTS = 'window feed micro sales cash passive no_best no_asset top missing unresolved control positive stops gross cost drawdown'.split()
SALES = 'window feed micro decision symbol entry exit reason units buy sell debit credit net gross settled cap'.split()
REVIEWS = 'window feed micro decision symbol status'.split()


def money(x):
    return fmt(amount(x))


def valid(row,d,symbol,feed,micro,rule):
    """Reconcile the full-cap archive, using rational tick endpoints for gross."""
    assert (row['feed'],int(row['micro']),row['symbol'],row['decision']) == (feed,micro,symbol,iso(d))
    assert row['status']=='ok' and row['entry']==iso(d+1)
    x=clock(row['exit'])
    assert d+1 <= x <= d+25 and row['reason']==('time' if x==d+25 else 'stop')
    q,b,s,paid,received,net,gross=(F(row[k]) for k in 'units buy sell debit credit net gross'.split())
    tick,step,low,high,floor,least,most=(F(rule[k]) for k in 'tick step minimum maximum min_funds quote_min quote_max'.split())
    assert tick>0 and step>0 and low<=q<=high and q%step==0
    stress=((b*F('.85')*DOWN)//tick)*tick
    for price in (b,s,stress):
        assert price>0 and price%tick==0 and max(floor,least)<=q*price<=most
    assert q*b>=F('.42') and (row['reason']!='stop' or s<=stress)
    extra=F(micro,10**6)
    assert paid==q*b*UP+extra and paid<=CAP<paid+step*b*UP
    assert received==q*s*DOWN-extra and received>0 and net==received-paid<=gross
    assert q*(s/DOWN-b/UP)<=gross<q*((s+tick)/DOWN-(b-tick)/UP)
    return x,paid,received


def funded(window,feed,micro,first,end,choices,offers,rules,control,passive):
    common=dict(window=window,feed=feed,micro=micro)
    sales,reviews=[],[]
    cash=peak=F(8)
    drawdown=F(0)
    pending=None

    def release(at):
        nonlocal cash,peak,drawdown,pending
        if pending and pending[0]<at:
            _,credit,sale=pending
            cash+=credit
            sale['settled']=money(cash)
            peak=max(peak,cash)
            drawdown=max(drawdown,peak-cash)
            sales.append(sale)
            pending=None

    for d in range(first,end,6):
        release(d)
        name=choices[d]
        key=dict(common,decision=iso(d),symbol=name)
        if not name:
            action='blank'
        elif pending:
            action='busy'
        elif d+25>=end:
            action='late'
        else:
            if min(CAP,cash/10)!=CAP:
                raise ValueError(('Reduced cap requires independent prices',key,money(cash)))
            quote=offers[d,name,micro]
            assert (quote['feed'],int(quote['micro']),quote['decision'],quote['symbol'])==(feed,micro,iso(d),name)
            if quote['status']=='ok':
                x,paid,received=valid(quote,d,name,feed,micro,rules[name])
                assert x<end and paid<=cash
                cash-=paid
                trade=dict(key,entry=iso(d+1),exit=iso(x),reason=quote['reason'],cap=money(CAP))
                for field in 'units buy sell debit credit net gross'.split():
                    trade[field]=money(quote[field])
                pending=x,received,trade
                action='bought'
            else:
                action=quote['status']
                assert action in ('close','open')
                assert not any(quote[k] for k in ('exit','net','debit','credit','gross'))
        reviews.append(dict(key,status=action))
    release(end)
    assert pending is None and len(sales)==sum(r['status']=='bought' for r in reviews)
    total=F(8)
    coin=defaultdict(F)
    nets=[]
    gross=F(0)
    prior=first-1
    for sale in sales:
        assert prior<clock(sale['decision'])
        prior=clock(sale['exit'])
        nets.append(F(sale['net']))
        coin[sale['symbol']]+=nets[-1]
        gross+=F(sale['gross'])
        total+=nets[-1]
        assert total==F(sale['settled'])
    assert total==cash and gross>=sum(nets)
    best=max([0,*nets])
    strongest=max([0,*coin.values()])
    top=min(k for k in coin if coin[k]==strongest) if strongest else ''
    account=dict(common,sales=len(sales),cash=money(cash),passive=money(passive),
                 no_best=money(cash-best),no_asset=money(cash-strongest),top=top,
                 missing=0,unresolved=0,control=money(control),positive=sum(x>0 for x in nets),
                 stops=sum(s['reason']=='stop' for s in sales),gross=money(gross),
                 cost=money(gross+8-cash),drawdown=money(drawdown))
    return account,sales,reviews


def synthetic():
    rule=dict(tick='.01',step='.001',minimum='.001',maximum='100',min_funds='.1',quote_min='.1',quote_max='100')
    coins={'BTC':rule,'SOL':rule}
    def sample(d,symbol,ref,m,delta):
        assert ref in (80,100,110)
        fee=F(m,10**6)
        sell=F(ref)*DOWN
        paid=F('.6012006')+fee
        received=F('.006')*sell*DOWN-fee
        return dict(status='ok',feed='kucoin',decision=iso(d),micro=str(m),entry=iso(d+1),
                    exit=iso(d+delta),symbol=symbol,reason='time' if delta==25 else 'stop',
                    buy='100.1',sell=money(sell),units='.006',debit=money(paid),credit=money(received),
                    net=money(received-paid),gross=money(F('.006')*(ref-100)))
    def expect(exc,fn):
        try:
            fn()
        except exc:
            return
        raise AssertionError('Malformed sample was accepted')
    for m in (0,200):
        names={0:'BTC',6:'SOL',12:'BTC',24:'SOL',42:'SOL',72:'BTC',78:'SOL',84:'BTC'}
        choices={t:names.get(t,'') for t in range(0,108,6)}
        offers={(t,names[t],m):sample(t,names[t],ref,m,x)
                for t,ref,x in [(0,80,6),(12,110,25),(42,110,25)]}
        for d,kind in ((72,'close'),(78,'open')):
            offers[d,names[d],m]=dict(feed='kucoin',micro=m,decision=iso(d),symbol=names[d],
                                      status=kind,exit='',net='',debit='',credit='',gross='')
        run=lambda rows:funded('test','kucoin',m,0,108,choices,rows,coins,8,8)
        a,s,r=run(offers)
        assert [v['status'] for v in r if v['symbol']]==['bought','busy','bought','busy','bought','close','open','late']
        assert r[3]['status']=='blank' and a['top']=='SOL' and a['stops']==1 and a['sales']==3
        assert F(a['cash'])==8+F('-.12216012')+2*F('.05748006')-6*F(m,10**6)
        assert a['no_best']==a['no_asset'] and a['drawdown']==money(8-F(s[0]['settled']))
        key=(0,'BTC',m)
        for bad in (dict(units='.005'),dict(reason='time'),dict(debit='.6'),dict(gross='1'),
                    dict(sell='79.925'),dict(entry=iso(0)),dict(exit=iso(26)),dict(credit='.50')):
            expect(AssertionError,lambda:run({**offers,key:{**offers[key],**bad}}))
        expect(KeyError,lambda:run({k:v for k,v in offers.items() if k!=key}))
        busy={t:'SOL' for t in range(0,180,6)}
        losses={(t,'SOL',m):sample(t,'SOL',80,m,1) for t in busy}
        expect(ValueError,lambda:funded('test','kucoin',m,0,180,busy,losses,coins,8,8))
        tied={t:{0:'SOL',30:'BTC'}.get(t,'') for t in range(0,60,6)}
        for price,top in ((110,'BTC'),(100,'')):
            pair={(t,n,m):sample(t,n,price,m,25) for t,n in tied.items() if n}
            c,_,_=funded('test','kucoin',m,0,60,tied,pair,coins,8,8)
            assert c['top']==top and (top or c['no_best']==c['no_asset']==c['cash'])
    print('Synthetic accounting cases passed in both fee arms')


def seal(create):
    assert S['freeze'](False)==FROZEN
    verified(HERE.parent/'Freeze.json',LEAD)
    pins=json.loads(verified(HERE/'Scheduled.json',SCHEDULED))
    verified(HERE/'Schedule.csv',pins['schedule'])
    verified(HERE/'Ledger.csv',pins['ledger'])
    return S['dump']('Arithmetic.json',dict(lead=LEAD,selector=SELECTOR,selector_seal=FROZEN,
        scheduled=SCHEDULED,control=CONTROLS,receipt=RECEIPT,rules=RULES,
        code=sha256(Path(__file__).read_bytes()).hexdigest(),fields=[ACCOUNTS,SALES,REVIEWS]),create)


def records(path,pin):
    return csv.DictReader(StringIO(verified(path,pin).decode('ascii')),strict=True)


def audit(pin,create):
    assert seal(False)==pin
    picks,offers=S['archives']()
    pins=json.loads(verified(HERE/'Scheduled.json',SCHEDULED))
    choices={(w,f):{} for w in START for f in FEEDS}
    dates=[(w,d) for w,first in START.items() for d in range(first,END,6)]
    for (w,d),row in zip(dates,records(HERE/'Schedule.csv',pins['schedule']),strict=True):
        assert (w,iso(d))==(row['window'],row['decision'])
        for f in FEEDS:
            assert row[f] in ('',picks[f][d])
            choices[w,f][d]=row[f]
    seen=set()
    for r in records(HERE/'Ledger.csv',pins['ledger']):
        w,f,d=r['window'],r['feed'],clock(r['decision'])
        assert (w,f,d) not in seen and picks[f][d]==r['symbol']!=''
        seen.add((w,f,d))
        keep=int(r['count'])>0 and min(F(r['base']),F(r['extra']))>0
        assert int(r['keep'])==int(keep) and choices[w,f][d]==(r['symbol'] if keep else '')
    assert seen=={(w,f,d) for w,d in dates for f in FEEDS if picks[f][d]}
    receipt=json.loads(verified(ROOT/'source/Receipt.json',RECEIPT))
    assert receipt['files']['Accounts.csv']==CONTROLS
    rules=json.loads(verified(ROOT.parent/'teams/quantity_hold/Rules.json',RULES))
    assert set(rules)==set(S['NAMES'])
    controls={}
    for row in records(ROOT/'source/Accounts.csv',CONTROLS):
        if row['mode']=='daily' and row['execution']==row['signal']:
            key=row['window'],row['execution'],int(row['micro'])
            assert key not in controls and int(row['missing'])==int(row['unresolved'])==0
            controls[key]=(F(row['cash']),F(row['passive']))
    keys=[(w,f,m) for w in START for f in FEEDS for m in (0,200)]
    assert set(keys)==set(controls)
    accounts,sales,reviews=[],[],[]
    for w,f,m in keys:
        a,trades,states=funded(w,f,m,START[w],END,choices[w,f],offers[f],rules,*controls[w,f,m])
        accounts.append(a)
        sales.extend(trades)
        reviews.extend(states)
        zec=sum(F(t['net']) for t in trades if t['symbol']=='ZEC')
        print(w,f,m,a['sales'],a['cash'],'no_best',a['no_best'],'no_asset',a['no_asset'],
              'top',a['top'],'ZEC net',money(zec),'states',dict(Counter(t['status'] for t in states)))
    assert len(accounts)==8 and len(reviews)==9744
    assert len({tuple(row[k] for k in REVIEWS[:4]) for row in reviews})==9744
    result={'Accounts.csv':(accounts,ACCOUNTS),'Sales.csv':(sales,SALES),'Reviews.csv':(reviews,REVIEWS)}
    files={name:S['table'](name,rows,fields,create) for name,(rows,fields) in result.items()}
    sizes={name:len(rows) for name,(rows,_) in result.items()}
    checks=['synthetic','schedule and ledger','archived full cap','tick and lot arithmetic',
            'conservation of cash','settlement order','strongest removals']
    passed=[(a['window'],a['feed'],a['micro']) for a in accounts
            if F(a['cash'])>max(8,F(a['passive']),F(a['control'])) and
            (a['window']!='full' or (a['sales']>=100 and min(F(a['no_best']),F(a['no_asset']))>8))]
    report=dict(files=files,sizes=sizes,inputs=dict(arithmetic=pin,lead=LEAD),tests=checks,
                passed=passed,usage='Historical research only. Restart overlaps full history.')
    print('Receipt.json',S['dump']('Receipt.json',report,create),'qualifying accounts',passed)


if __name__=='__main__':
    if not (__debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
            and sys.version_info[:2]==(3,12)):
        raise SystemExit('Use Python 3.12 -B -I -S')
    action,*args=sys.argv[1:]
    assert action in ('test','seal','score','verify')
    synthetic()
    if action=='seal':
        print('Arithmetic.json',seal(True))
    elif action!='test':
        audit(args[0],action=='score')
