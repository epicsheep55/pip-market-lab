"""Independent, entirely local reconstruction of the two input calendars."""
from __future__ import annotations
import csv, datetime as dt, json
from decimal import Decimal as D
from pathlib import Path
from hashlib import sha256

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
DAY = dt.timedelta(days=1)
EPOCH = dt.date(1970, 1, 1)
COLUMNS = 'COST EEM EFA GLD GOOGL IEF IWM JNJ JPM KO NVDA QQQ SPY WMT XLB XLE XLF XLI XLK XLP XLU XLV XLY XOM'.split()
ARCHIVE = 'ec0613849d7e144feb07d2ba2b755a21f737d2e7e0cc6462ba29ef45f2b6cea8'
CRYPTO_DAYS = (dt.date(2019,11,1), dt.date(2026,11,30))
NYSE_DAYS = (dt.date(2014,12,31), dt.date(2026,7,17))

def require(test, message):
    if not test:
        raise ValueError(message)

def digest(raw):
    return sha256(raw).hexdigest()

def fixed_data(path: Path, pin: str):
    require(path == path.resolve() and path.is_relative_to(LAB), 'Unapproved input path')
    raw = path.read_bytes()
    require(digest(raw)==pin, f'Wrong digest for {path.name}')
    return raw

def days(first, last):
    d = first
    while d <= last:
        yield d
        d += DAY

def closed_days():
    """Enumerate observed closures over the partial 2014 and 2015–26 interval."""
    fri = ('2015-04-03 2016-03-25 2017-04-14 2018-03-30 2019-04-19 '
           '2020-04-10 2021-04-02 2022-04-15 2023-04-07 2024-03-29 '
           '2025-04-18 2026-04-03 2018-12-05 2025-01-09')
    answer = set(map(dt.date.fromisoformat,fri.split()))
    for y in range(2015,2027):
        jan = dt.date(y,1,1)
        # No Friday holiday when January 1 is Saturday and would close the year early.
        if jan.weekday() < 5: answer.add(jan)
        elif jan.weekday() == 6: answer.add(jan+DAY)
        observed = [(7,4),(12,25)] + ([(6,19)] if y>=2022 else [])
        for m,t in observed:
            d = dt.date(y,m,t)
            answer.add(d + DAY * {5:-1, 6:1}.get(d.weekday(),0))
        for m,w,k in [(1,0,2),(2,0,2),(5,0,-1),(9,0,0),(11,3,3)]:
            dates = [d for d in days(dt.date(y,m,1),dt.date(y,m+1,1)-DAY) if d.weekday()==w]
            answer.add(dates[k])
    return answer

def us_days(first=NYSE_DAYS[0], last=NYSE_DAYS[1]):
    closed = closed_days()
    return [d for d in days(first,last) if d.weekday() < 5 and d not in closed]

def money(s):
    value=D(s)
    require(value.is_finite() and value>0 and value < D('1e20'), 'Nonpositive or invalid numeric value')
    return value

def rows(raw, expected):
    it = csv.reader(raw.decode('ascii').splitlines(),strict=True)
    require(next(it,[])==expected,'Unexpected fields')
    for item in it:
        require(len(item)==len(expected),'Unexpected record length')
        yield item

def parse_fund(raw, calendar=None):
    expected=calendar if calendar is not None else us_days()
    close={}
    for d, (s,*fields) in zip(expected,rows(raw,['Date']+COLUMNS),strict=True):
        require(str(d)==s and d not in close,'Missing or duplicate US trading date')
        parsed=list(map(money,fields))
        close[d]=parsed[COLUMNS.index('SPY')]
    return close

def parse_coin(raw, aux, calendar=None):
    expected = calendar if calendar is not None else days(*CRYPTO_DAYS)
    output={}
    trades=rows(aux,['open_ms','volume','close_ms','trades'])
    candles=rows(raw,['date','open','high','low','close'])
    for d, (stamp,*prices), (a,v,b,n) in zip(expected,candles,trades,strict=True):
        t=(d-EPOCH).days*86_400_000
        require(str(d)==stamp and d not in output and int(a)==t and int(b)==t+86_399_999,'Wrong crypto trading day')
        q=money(v)
        require(int(n)>0,'No transactions')
        op,hi,lo,cl=map(money,prices)
        require(lo<=min(op,cl) and hi>=max(op,cl),'Invalid range')
        require(all((D(p)*10**8).to_integral_exact()==D(p)*10**8 for p in prices),'Excess crypto decimals')
        output[d] = (op,hi,lo,cl,q)
    return output

def load(equity_pin):
    eq=LAB/'multi_asset'/'Adjusted.csv'
    px=parse_fund(fixed_data(eq,equity_pin))
    ref=LAB/'three_places'
    files=json.loads(fixed_data(ref/'Source.json',ARCHIVE))['sources']
    coin={}
    for sym in ['BTC','ETH']:
        names=['prices/'+sym+'.csv','support/'+sym+'.csv']
        coin[sym]=parse_coin(*(fixed_data(ref/key,files[key]) for key in names))
    return px, coin
