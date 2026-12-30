"""PIP-240 public comparison only. Strict source and asynchronous calendar checks."""
from __future__ import annotations
from pathlib import Path
from decimal import Decimal as D
from dataclasses import dataclass
from datetime import date,timedelta
import csv,io,json,re,hashlib
HERE=Path(__file__).resolve().parent
LAB=HERE.parent.parent
OLD='ec0613849d7e144feb07d2ba2b755a21f737d2e7e0cc6462ba29ef45f2b6cea8'
DAY=timedelta(days=1)
BASE=date(1970,1,1)
COINS=('BTC','ETH')
ASSETS=('SPY',)+COINS
COLUMNS='Date COST EEM EFA GLD GOOGL IEF IWM JNJ JPM KO NVDA QQQ SPY WMT XLB XLE XLF XLI XLK XLP XLU XLV XLY XOM'.split()
def check(ok,message):
    if not ok:raise ValueError(message)
def sha(b):
    return hashlib.sha256(b).hexdigest()
def read(p,pin=None):
    check(p.is_file() and p.resolve()==p and LAB in p.parents,'path')
    b=p.read_bytes()
    if pin is not None:check(sha(b)==pin,'source pin '+p.name)
    return b
def number(s):
    check(isinstance(s,str) and len(s)<=64 and re.fullmatch('[0-9]+(?:[.][0-9]+)?(?:[eE][+-]?[0-9]{1,3})?',s),'number')
    q=D(s)
    check(q.is_finite() and q>0,'non-positive')
    return q
def rows(data):
    return csv.reader(io.StringIO(data.decode('ascii'),newline=''),strict=True)
def old_coin(p,v):
    ps=rows(p)
    vs=rows(v)
    check(next(ps)==['date','open','high','low','close'] and next(vs)==['open_ms','volume','close_ms','trades'],'pair header')
    target=date(2019,11,1)
    result={}
    for a,b in zip(ps,vs,strict=True):
        check(len(a)==5 and a[0]==target.isoformat() and len(b)==4,'price sequence')
        ts=(target-BASE).days*86400000
        check(b[0]==str(ts) and b[2]==str(ts+86399999) and b[3].isdecimal() and int(b[3])>0,'stamp or trades')
        o,h,l,c=map(number,a[1:])
        check(l<=min(o,c) and max(o,c)<=h,'range')
        result[target]=(o,c,number(b[1]))
        target+=DAY
    check(target==date(2026,12,1),'pair coverage')
    return result
def stock(b):
    ss=rows(b)
    check(next(ss)==COLUMNS,'equity columns')
    prev=None;book={}
    for row in ss:
        check(len(row)==len(COLUMNS),'equity width')
        d=date.fromisoformat(row[0])
        check(d.isoformat()==row[0] and d.weekday()<5,'equity day')
        if prev is not None:check(prev<d<=prev+4*DAY,'equity calendar')
        book[d]=number(row[COLUMNS.index('SPY')])
        prev=d
    check(min(book)==date(2014,12,31) and max(book)==date(2026,7,17),'equity date range')
    check(date(2025,1,9) not in book and date(2018,12,5) not in book,'US closures')
    return book

def next_month(d):
    return (d.replace(day=28)+4*DAY).replace(day=1)
def months(first,last):
    m=first
    while m<=last:
        yield m
        m=next_month(m)
@dataclass(frozen=True)
class Quote:
    day:date
    px:tuple[D,D,D]
    volume:tuple[D,D]
@dataclass(frozen=True)
class Block:
    ym:str
    prev:tuple[D,D,D]
    risk:bool
    sale:Quote
    buy:Quote
    pay_mark:tuple[D,D,D]
    end:Quote
    last_stock:date

def blocks(spy,coins):
    def stock_day(d):
        for z in range(5):
            if d-z*DAY in spy:return d-z*DAY
        raise ValueError('stale stock date')
    def mark(d):
        return (spy[stock_day(d)],)+(tuple(coins[n][d][1] for n in COINS))
    def opening(s):
        return Quote(s,(spy[s],)+tuple(coins[n][s+DAY][0] for n in COINS),tuple(coins[n][s-DAY][2] for n in COINS))
    seq=[]
    for m in months(date(2020,1,1),date(2026,6,1)):
        z=next_month(m)-DAY
        days=[m+DAY*t for t in range(z.day) if m+DAY*t in spy]
        check(17<=len(days)<=23 and days[-1]==stock_day(z),'US session coverage')
        prev=mark(m-DAY)
        prev2=mark((m-DAY).replace(day=1)-DAY)
        on=all(x>y for x,y in zip(prev,prev2))
        end=Quote(z,mark(z),tuple(coins[n][z-DAY][2]for n in COINS))
        seq.append(Block(m.isoformat()[:7],prev,on,opening(days[0]),opening(days[4]),mark(days[4]-DAY),end,days[-1]))
    check(len(seq)==78,'month count')
    return seq
def archive(pin):
    check(re.fullmatch('[0-9a-f]{64}',pin),'equity pin')
    orig=LAB/'three_places'
    source=json.loads(read(orig/'Source.json',OLD))['sources']
    coins={}
    checked={}
    for n in COINS:
        pair=[]
        for part in ('prices','support'):
            name=f'{part}/{n}.csv'
            pair.append(read(orig/name,source[name]))
            checked[name]=source[name]
        coins[n]=old_coin(*pair)
    spy=stock(read(LAB/'multi_asset'/'Adjusted.csv',pin))
    return blocks(spy,coins),dict(stock=pin,source=OLD,files=checked,stock_sessions=len(spy),btc_days=len(coins['BTC']),eth_days=len(coins['ETH']))
