"""Read and verify the original daily spot panel independently."""
import csv
import hashlib
import io
import json
import sys
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
OLD = HERE.parents[2] / 'three_places'
SOURCE = 'ec0613849d7e144feb07d2ba2b755a21f737d2e7e0cc6462ba29ef45f2b6cea8'
ORIGINAL = '7b64909797b068d96a8b087e81ab186f299bc7e11333ce3da026eac7ee7f6b04'
NAMES = 'ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP'.split()
START, LAST = date(2019, 11, 1), date(2026, 11, 30)
DAY = timedelta(days=1)
SCALE = 10**8


def check(condition, context='inconsistent record'):
    if not condition:
        raise ValueError(context)


def runtime():
    check(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
          and sys.dont_write_bytecode, 'use Python 3.12 -B -I -S')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pinned(filename, expected):
    check(filename == filename.resolve())
    b = filename.read_bytes()
    check(sha(b) == expected, 'changed source ' + str(filename))
    return b


def save(name, obj):
    p = HERE / name
    check(p == p.resolve() and p.parent == HERE)
    raw = (json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode()
    if not p.exists():
        with p.open('xb') as f:
            f.write(raw)
    check(raw == p.read_bytes(), 'conflicting version of ' + name)
    return sha(raw)


def calendar(first, last):
    for i in range((last - first).days + 1):
        yield first + i * DAY


def as_units(x):
    amount = Fraction(x) * SCALE
    check(amount.denominator == 1 and amount > 0)
    return amount.numerator


class Prices(NamedTuple):
    o: int
    h: int
    l: int
    c: int


def panel():
    meta = json.loads(pinned(OLD / 'Source.json', SOURCE))
    proofs = meta['sources']
    days = {d: {} for d in calendar(START, LAST)}
    check(meta['calendar_days'] == len(days) and meta['price_rows'] == len(days)*len(NAMES))
    check(all(Fraction(meta['minimum'][s + 'USDT']) > Fraction(62, 100) for s in NAMES))
    for filename in ('Plan.md', 'Freeze.json', 'Reference.json', 'Requests.json'):
        pinned(OLD / filename, proofs[filename])
    for sym in NAMES:
        records = []
        for folder, fields in (('prices', 'date open high low close'), ('support', 'open_ms volume close_ms trades')):
            filename = f'{folder}/{sym}.csv'
            rows = csv.reader(io.StringIO(pinned(OLD / filename, proofs[filename]).decode('ascii')))
            check(next(rows) == fields.split())
            records.append(rows)
        for d, bar, ancillary in zip(days, *records, strict=True):
            check(d.isoformat() == bar[0])
            first, volume, last, trades = ancillary
            ms = (d - date(1970, 1, 1)).days * 86400000
            check(int(first) == ms and int(last) == ms + 86399999)
            check(Fraction(volume) > 0 and int(trades) > 0)
            price = Prices(*map(as_units, bar[1:]))
            check(price.l <= min(price.o, price.c) <= max(price.o, price.c) <= price.h)
            days[d][sym] = price
    return days


if __name__ == '__main__':
    runtime()
    tape = panel()
    print(len(tape), 'days and', sum(map(len, tape.values())), 'price and support pairs')
