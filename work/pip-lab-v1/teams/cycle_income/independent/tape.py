"""Local, sealed, whole-calendar proof of source coverage for PIP-221."""
from __future__ import annotations
import csv
import hashlib
import io
import json
import pathlib
import re
import sys
from datetime import date, timedelta
from typing import NamedTuple

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2] / 'three_places'
INDEX = 'ec0613849d7e144feb07d2ba2b755a21f737d2e7e0cc6462ba29ef45f2b6cea8'
COINS = 'ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP'.split()
BEGIN = date(2019, 11, 1)
FINAL = date(2026, 11, 30)
NDAY = (FINAL - BEGIN).days + 1
CLOCK = [(BEGIN + timedelta(days=i)) for i in range(NDAY)]
EPOCH = date(1970, 1, 1)
SCALE = 10 ** 8

def need(condition, why='check failed'):
    if not condition:
        raise ValueError(why)

def sig(blob):
    return hashlib.sha256(blob).hexdigest()

def blob(path):
    need(path.is_file() and path.resolve() == path, 'bad path')
    return path.read_bytes()

def check(path, sha):
    raw = blob(path)
    need(sig(raw) == sha, path.name)
    return raw

def exact(strval):
    need(re.fullmatch(r'(?:0|[1-9][0-9]*)(?:\.[0-9]{1,8})?', strval), 'positive fixed decimal')
    head, _, frac = strval.partition('.')
    n = int(head) * SCALE + int(frac.ljust(8,'0'))
    need(n > 0, 'positive value')
    return n

class Day(NamedTuple):
    open:int
    high:int
    low:int
    close:int
    volume:int
    count:int

def decode(t,price,support):
    need(len(price)==5 and len(support)==4, 'width')
    need(price[0]==t.isoformat(), 'date')
    o,h,l,c=map(exact,price[1:])
    need(l <= min(o,c) and max(o,c) <= h, 'OHLC')
    begin = (t-EPOCH).days * 86400000
    need(support[0]==str(begin) and support[2]==str(begin+86399999), 'UTC ms')
    need(re.fullmatch('[1-9][0-9]*',support[3]), 'trade count')
    return Day(o,h,l,c,exact(support[1]),int(support[3]))

def rows(raw,header):
    reader=csv.reader(io.StringIO(raw.decode('ascii'), newline=''), strict=True)
    need(next(reader,None) == header.split(','), 'schema')
    return reader

def panel():
    manifest=json.loads(check(ROOT/'Source.json',INDEX).decode('utf8'))
    need(manifest['price_rows']==31044 and manifest['calendar_days']==NDAY==2587)
    files=manifest['sources']
    expected={'Plan.md','Freeze.json','Reference.json','Requests.json'}
    for quote in COINS:
        expected.update(f'{key}/{quote}.csv' for key in ('prices','support'))
    need(set(files)==expected,'files')
    for f in expected:
        if not f.endswith('.csv'):
            check(ROOT/f, files[f])
    p={}
    for quote in COINS:
        def seq(key,cols):
            f=f'{key}/{quote}.csv'
            return rows(check(ROOT/f,files[f]),cols)
        prices=seq('prices','date,open,high,low,close')
        volumes=seq('support','open_ms,volume,close_ms,trades')
        p[quote] = [decode(t,a,b) for t,a,b in zip(CLOCK,prices,volumes,strict=True)]
    return p

def save(name, obj):
    path=HERE/name
    need(path.parent == HERE and path.resolve()==path)
    raw=(json.dumps(obj,sort_keys=True,separators=(',',':'))+'\n').encode('ascii')
    if not path.exists():
        with path.open('xb') as out:
            out.write(raw)
    need(raw==blob(path),'changed '+name)
    print(name,sig(raw))

if __name__ == '__main__':
    need(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site and __debug__)
    p=panel()
    save('Coverage.json', dict(tape=sig(blob(HERE/'tape.py')),index=INDEX,names=list(p),count=sum(map(len,p.values())),days=NDAY,from_day=str(BEGIN),through=str(FINAL),rows_per_day=12,coverage='full',assets={k:dict(days=len(v),min_trade_count=min(x.count for x in v),smallest_base_at_low_1e16=min(x.volume*x.low for x in v)) for k,v in p.items()}))
