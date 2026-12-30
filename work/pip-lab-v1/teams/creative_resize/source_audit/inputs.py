"""Read and validate only the saved public study. All timestamps in UTC."""
import csv
import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[2] / 'three_places'
PINS = {
    'Code.json':'0d4bf2de9f7f3f7b6852ee9ac3ab02b2a221604ca760f98f4a1e1ef02fcbd93b',
    'Computed.json':'7b64909797b068d96a8b087e81ab186f299bc7e11333ce3da026eac7ee7f6b04',
}
SYMBOLS = 'ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP'.split()
FIRST, LAST = date(2019,11,1), date(2026,11,30)
DAY = timedelta(days=1)
CALENDAR = [FIRST+i*DAY for i in range((LAST-FIRST).days+1)]
MS = 86_400_000


def need(ok, why):
    if not ok:
        raise ValueError(str(why))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(name):
    return json.loads((BASE/name).read_bytes())


def rows(name):
    with (BASE/name).open(encoding='utf-8-sig',newline='') as f:
        yield from csv.DictReader(f)


def utc(stamp):
    return datetime.strptime(stamp,'%Y-%m-%d %H:%M:%S UTC').replace(tzinfo=UTC)


def epoch(day):
    return (day-date(1970,1,1)).days*MS


def verify():
    checked = {}
    def confirm(pins):
        for name, want in pins.items():
            need(sha(BASE/name)==want, name)
            checked[name] = want
    confirm(PINS)
    for name in PINS:
        confirm(load(name))
    src = load('Source.json')
    confirm(src['sources'])
    lock = load('Freeze.json')
    need(lock['sha256']==sha(BASE/'Plan.md'), 'design')
    frozen = datetime.fromisoformat(lock['frozen_utc'])
    requests = load('Requests.json')
    markets = load('Reference.json')['market']
    need([rec['symbol'] for rec in markets]==[x+'USDT' for x in SYMBOLS], 'markets')
    sizes, bars = {}, {}
    for s, q, m in zip(SYMBOLS,requests,markets,strict=True):
        need(q['symbol']==m['symbol'] and q['timeZone']=='UTC' and q['interval']=='1d', 'request')
        pos = epoch(FIRST)
        for part in q['parts']:
            need(utc(part['queried_utc'])>frozen and pos==part['startTime'],s)
            need(part['limit']==part['count'] and 0<part['count']<=1000, 'count')
            pos += part['count']*MS
            need(pos==part['endTime']+1, 'end')
        need(pos==epoch(LAST)+MS, 'coverage')
        need(m['status']=='TRADING' and m['permitted'] and utc(m['asof'])>frozen, 'market flags')
        notional, = m['notional']
        lot, = m['size']
        boundary = notional['minNotional']
        need(notional['filterType']=='NOTIONAL' and notional['applyMinToMarket'] and
             notional['avgPriceMins']==5 and Decimal(boundary)==(1 if s=='DOGE' else 5), 'minimum')
        need(src['minimum'][m['symbol']]==boundary and lot['filterType']=='LOT_SIZE', s)
        need(Decimal(lot['stepSize'])>0 and Decimal(lot['minQty'])>0, 'lot size')
        sizes[m['symbol']] = dict(minimum=boundary, asof=m['asof'], minimum_qty=lot['minQty'],
                                  step=lot['stepSize'], market_average_minutes=notional['avgPriceMins'])
        bars[s] = {}
        for d,p,v in zip(CALENDAR,rows(f'prices/{s}.csv'),rows(f'support/{s}.csv'),strict=True):
            need(p['date']==str(d) and int(v['open_ms'])==epoch(d) and
                 int(v['close_ms'])==epoch(d)+MS-1 and Decimal(v['volume'])>0 and int(v['trades'])>0,(s,d))
            ticks = [Decimal(p[k])*10**8 for k in ('open','high','low','close')]
            need(all(x==int(x) for x in ticks), 'precision')
            o,h,l,c = map(int,ticks)
            need(0<l<=min(o,c)<=max(o,c)<=h,(s,d))
            bars[s][d] = (o,l,c)
    size = sum(map(len,bars.values()))
    need(src['price_rows']==size==31044 and src['calendar_days']==len(CALENDAR)==2587, 'panel')
    need(src['count_over_ticket']==len(sizes)==12,'minimum count')
    return bars, dict(verified_files=len(checked), frozen=lock['frozen_utc'], pins=PINS,
                      source=checked['Source.json'], first=str(FIRST),last=str(LAST),
                      symbols=len(bars), days=len(CALENDAR), bars=size, missing=0,
                      references=sizes, pages=sum(len(q['parts']) for q in requests))
