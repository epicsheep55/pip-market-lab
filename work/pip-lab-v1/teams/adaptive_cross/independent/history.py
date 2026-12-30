"""PIP-254 critic. Read only validated local inputs, never export source prices."""
from calendar import monthrange
import csv
from datetime import date, timedelta
from decimal import Decimal
import hashlib
import io
import json
from pathlib import Path


HOME = Path(__file__).resolve().parent
LAB = HOME.parents[2]
DAY = timedelta(days=1)
EQUITY = ('SPY', 'QQQ', 'NVDA', 'GOOGL')
COINS = ('BTC', 'ETH')
SYMBOLS = EQUITY + COINS
STOCK_PIN = '09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58'
SOURCE_PIN = 'ec0613849d7e144feb07d2ba2b755a21f737d2e7e0cc6462ba29ef45f2b6cea8'


def require(truth, message):
    if not truth:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def number(s):
    val = Decimal(s)
    require(val.is_finite() and val > 0, 'Invalid quote or activity')
    return val


def load():
    pins = {}
    def file(name, expected):
        path = LAB / name
        require(path.is_file() and path == path.resolve() and LAB in path.parents, 'Source path')
        data = path.read_bytes()
        require(digest(data) == expected, 'Hash mismatch ' + name)
        pins[name] = expected
        return data

    def table(name, expected):
        return csv.DictReader(io.StringIO(file(name, expected).decode('ascii')), strict=True)

    source = json.loads(file('three_places/Source.json', SOURCE_PIN))['sources']
    stocks = {}
    previous = None
    for row in table('multi_asset/Adjusted.csv', STOCK_PIN):
        d = date.fromisoformat(row['Date'])
        require(d.weekday() < 5 and (previous is None or 0 < (d-previous).days <= 4), 'Session order')
        stocks[d] = {k:number(row[k]) for k in EQUITY}
        previous = d
    require(len(stocks) == 2902 and min(stocks) == date(2014,12,31) and
            max(stocks) == date(2026,7,17) and date(2025,1,9) not in stocks, 'US session coverage')
    opens, closes, volumes = {}, {}, {}
    for token in COINS:
        p, v = (f'{part}/{token}.csv' for part in ('prices', 'support'))
        trades = table('three_places/'+p, source[p])
        activity = table('three_places/'+v, source[v])
        d = date(2019,11,1)
        for t, a in zip(trades, activity, strict=True):
            stamp = (d-date(1970,1,1)).days*86400000
            require(t['date'] == str(d) and int(a['open_ms']) == stamp and
                    int(a['close_ms']) == stamp+86399999 and int(a['trades']) > 0, 'UTC gap')
            o, c, lo, hi = (number(t[k]) for k in ('open','close','low','high'))
            require(lo <= o <= hi and lo <= c <= hi, 'Inconsistent daily quote')
            opens.setdefault(d,{})[token] = o
            closes.setdefault(d,{})[token] = c
            volumes.setdefault(d,{})[token] = number(a['volume'])
            d += DAY
        require(d == date(2026,12,1), 'Crypto truncation')
    return Archive(stocks, opens, closes, volumes), pins


def month(i):
    d = date(2020 + i//12, i%12+1, 1)
    return [d + j*DAY for j in range(monthrange(d.year,d.month)[1])]


class Archive:
    def __init__(self, stocks, opens, closes, volumes):
        self.close = {}
        self.open = opens
        self.volume = volumes
        self.sessions = []
        self.days = []
        self.stocks = stocks
        self.ends = {}
        for i in range(-2,78):
            dates = month(i)
            self.ends[i] = dates[-1]
            for day in dates:
                prev = day
                while prev not in stocks:
                    prev -= DAY
                    require(day-prev < DAY*4, 'Unexpected stock gap')
                self.close[day] = stocks[prev] | closes[day]
            if i >= 0:
                sessions = [d for d in dates if d in stocks]
                require(17 <= len(sessions) <= 23, 'Monthly calendar')
                self.sessions.append(sessions)
                self.days.append(dates)
