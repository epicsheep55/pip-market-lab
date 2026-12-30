"""Independent accounting challenge. Uses sealed sales, exact fractions, and the released archive."""
from fractions import Fraction as F
from pathlib import Path
from datetime import datetime, UTC
from decimal import Decimal as D
import collections, csv, hashlib, json, sys

assert sys.version_info[:2]==(3,12) and __debug__ and sys.dont_write_bytecode
HOME=Path(__file__).resolve().parent
ARCHIVE=HOME.parents[2]/'venue_public'

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def save(name, obj):
    data=(json.dumps(obj,sort_keys=True,separators=(',',':'),default=str)+'\n').encode('ascii')
    f=HOME/name
    if f.exists():
        assert data==f.read_bytes()
    else:
        with f.open('xb') as o:
            o.write(data)
    print(name,sha(f))

def money(f):
    return str(D(f.numerator)/D(f.denominator))

def month(t):
    return datetime.fromtimestamp(t,UTC).strftime('%Y-%m')

def check():
    receipt=json.loads((HOME/'Receipt.json').read_bytes())
    assert receipt['records']==sha(HOME/'Results.json')
    assert receipt['freeze']==sha(HOME/'Transport.json')
    frozen=json.loads((HOME/'Transport.json').read_bytes())
    assert all(sha(HOME/file)==h for file,h in frozen['sha256'].items())
    all_paths=json.loads((HOME/'Results.json').read_bytes())
    info={item['baseCurrency']:item for item in json.loads((HOME.parents[1]/'spot_fit_213'/'kucoin_rules.json').read_bytes())['items']}
    prices={}
    for coin in info:
        path=ARCHIVE/(coin+'.csv')
        assert sha(path)==receipt['coverage'][coin]['digest']
        with path.open('r',encoding='ascii',newline='') as f:
            lookup={int(row['epoch']):row for row in csv.DictReader(f)}
        prices[coin]=lookup
    assert set(all_paths)=={f'{k}/{s}/{m}' for k in (1,3) for s in (0,10,40) for m in ('pay','retain')}
    report={}
    checks=collections.Counter()
    for key,record in all_paths.items():
        slots,bp,mode=key.split('/')
        slots=int(slots)
        rate=F(int(bp),10000)
        ev=collections.defaultdict(F)
        active=collections.defaultdict(set)
        cursor={}
        fees=F(0)
        blocked=0
        max_open=0
        for row in record['sales']:
            d,coin,e,x,kind,q,a,b,debit,credit,net,excess=row
            q,a,b,debit,credit,net=map(F,(q,a,b,debit,credit,net))
            assert d%21600==0 and d+3600==e and 0<=x-e<=86400
            assert d not in cursor and d+25*3600<int(datetime(2026,12,28,tzinfo=UTC).timestamp())
            cursor[d]=coin
            assert (x-e==86400)==(kind=='time')
            assert coin not in active[d] and len(active[d])<slots
            for hour in range(e,x+1,3600):
                assert coin not in active[hour]
                active[hour].add(coin)
                max_open=max(max_open,len(active[hour]))
                assert len(active[hour])<=slots
            src=prices[coin]
            rules=info[coin]
            step=F(rules['baseIncrement'])
            tick=F(rules['priceIncrement'])
            assert q%step==a%tick==b%tick==0
            assert F(rules['baseMinSize'])<=q<=F(rules['baseMaxSize'])
            assert a-tick<F(src[e]['open'])*(1+rate)<=a
            limit=a*F(17,20)
            for hour in range(e,x,3600):
                assert F(src[hour]['low'])>limit
            if kind=='stop':
                assert F(src[x]['low'])<=limit
                trigger=min(limit,F(src[x]['open']))
            else:
                assert kind=='time'
                trigger=F(src[x]['open'])
            assert b<=trigger*(1-rate)<b+tick
            assert debit*1000==1001*a*q and credit*1000==999*b*q and credit-debit==net
            assert q*a*100<=F(src[d]['turnover'])
            assert excess is (q*b*100>F(src[x-3600]['turnover']))
            blocked+=int(excess)
            fees+=(q*a+q*b)/1000
            ev[x]+=net
            checks['verified_sale']+=1
        payout=F(0)
        previous=F(40000)
        grouped=collections.defaultdict(F)
        for t,pnl in ev.items():
            grouped[month(t)]+=pnl
        first_year=F(0)
        for i,row in enumerate(record['months']):
            label,capital,cash,pnl,amount,n,stops=row
            capital,cash,pnl,amount=map(F,(capital,cash,pnl,amount))
            assert grouped[label]==pnl
            realized=[z for z in record['sales'] if month(z[3])==label]
            assert n==len(realized) and stops==sum(z[4]=='stop' for z in realized)
            carried=sum((F(z[8]) for z in record['sales'] if month(z[2])<=label<month(z[3])),F(0))
            carried+=sum((F(z[2]) for z in record['carried'] if month(z[0]+3600)<=label),F(0))
            assert capital==previous+pnl-amount and capital==cash+carried
            limit=max(F(0),min(previous+pnl-40000,cash+amount,F(4000)))
            expected=F((limit*100)//1,100) if mode=='pay' and i<16 else 0
            assert amount==expected
            payout+=amount
            previous=capital
            checks['verified_month']+=1
            if i<12:
                first_year+=pnl
        curve=peak=F(40000)
        worst=F(0)
        for hour in sorted(ev):
            curve+=ev[hour]
            peak=max(peak,curve)
            worst=max(worst,peak-curve)
        if record['frozen'] is None:
            assert curve==previous+payout and worst==F(record['settled_dd'])
            checks['verified_decline']+=1
        report[key]=dict(year=money(first_year) if len(record['months'])>=12 else None,
                         months=len(record['months']),fees=money(fees),paid=money(payout),
                         over_limit=blocked,maximum_open=max_open,sales=len(record['sales']))
    save('Accounting.json',dict(code=sha(Path(__file__)),results=receipt['records'],checks=dict(checks),cases=report))

if __name__=='__main__':
    check()
