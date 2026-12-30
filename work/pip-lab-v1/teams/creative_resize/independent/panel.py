"""Sealed local data reader. All price ticks are in 1e-8 USDT."""
from collections import namedtuple
import csv
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import io
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
ROOT = LAB / 'three_places'
TEAM = HERE.parent
TICKERS = 'ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP'.split()
DAY = timedelta(days=1)
FIRST = date(2019,11,1)
LAST = date(2026,11,30)
ORIGIN = date(1970,1,1)
SOURCE = 'ec0613849d7e144feb07d2ba2b755a21f737d2e7e0cc6462ba29ef45f2b6cea8'
ORIGINAL = '7b64909797b068d96a8b087e81ab186f299bc7e11333ce3da026eac7ee7f6b04'
Bar = namedtuple('Bar', 'opening high low close')


def require(test, msg):
    if not test:
        raise ValueError(str(msg))


def digest(data):
    return sha256(data).hexdigest()


def verified(rel, sha):
    data = (ROOT / rel).read_bytes()
    require(len(sha) == 64 and digest(data) == sha, 'source mismatch ' + rel)
    return data


def rows(data):
    return list(csv.DictReader(io.StringIO(data.decode('utf-8-sig'))))


def ticks(price):
    number = Decimal(price) * 100_000_000
    require(number.is_finite() and number > 0 and number == int(number), 'invalid price')
    return int(number)


def candles(prices, info):
    count = (LAST - FIRST).days + 1
    require(len(prices) == len(info) == count, 'unpaired or missing days')
    result = {}
    for i, (r,s) in enumerate(zip(prices,info,strict=True)):
        d = FIRST + DAY*i
        require(d.isoformat() == r['date'], 'unexpected day')
        stamp = (d-ORIGIN).days * 86_400_000
        require(int(s['open_ms']) == stamp and int(s['close_ms']) == stamp + 86_399_999, 'bad clock')
        require(Decimal(s['volume']) > 0 and int(s['trades']) > 0, 'inactive day')
        b = Bar(*(ticks(r[k]) for k in ('open','high','low','close')))
        require(b.high >= max(b.opening,b.close) and b.low <= min(b.opening,b.close), 'OHLC')
        result[d] = b
    return result


def panel():
    manifest = json.loads(verified('Source.json', SOURCE))
    stamps = manifest['sources']
    verified('Plan.md', stamps['Plan.md'])
    output = {}
    for symbol in TICKERS:
        rel = [f'{folder}/{symbol}.csv' for folder in ('prices','support')]
        output[symbol] = candles(*(rows(verified(f, stamps[f])) for f in rel))
    require(sum(map(len,output.values())) == manifest['price_rows'] == 31_044, 'panel mismatch')
    require(all(Decimal(manifest['minimum'][s+'USDT']) > Decimal('0.62') for s in TICKERS),
            'ticket minimum no longer blocks a symbol')
    return output


def ranking(data, day, omission):
    # Information as of the Saturday close, frozen before Sunday opens.
    end = day - DAY*2
    start = end - DAY*28
    require(day.weekday() == 0 and end.weekday() == 5, 'bad review clock')
    moves = {s:Fraction(data[s][end].close,data[s][start].close) for s in TICKERS if s != omission}
    order = sorted((s for s,v in moves.items() if v > 1), key=lambda s:(-moves[s], s))
    return order


def as_csv(records):
    out = io.StringIO(newline='')
    writer = csv.DictWriter(out, fieldnames=list(records[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(records)
    return out.getvalue().encode()


def emit(rel, data):
    path = HERE/rel
    if path.exists():
        require(path.read_bytes() == data, 'independent answer changed ' + rel)
    else:
        with path.open('xb') as f:
            f.write(data)


def encode(obj):
    return (json.dumps(obj,indent=2,sort_keys=True) + '\n').encode()
