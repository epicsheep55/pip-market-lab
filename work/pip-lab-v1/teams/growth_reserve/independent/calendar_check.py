"""Rebuild the NYSE day grid, BTC/ETH UTC tapes and asynchronous closing marks locally."""
from __future__ import annotations

import calendar
import csv
from datetime import date, timedelta
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
SPY = "multi_asset/Adjusted.csv"
COINS = "three_places/Source.json"
DIGEST = {
    SPY: "09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58",
    COINS: "ec0613849d7e144feb07d2ba2b755a21f737d2e7e0cc6462ba29ef45f2b6cea8",
    "three_places/prices/BTC.csv": "c188c1e22632940df44c1698e2b2aa93021dcec2027bcdd70b9f7e4a62871bc2",
    "three_places/prices/ETH.csv": "93536644beb8bcb54cd7f0c882338e673dfc56e528730e70c0ac652c647eeb2d",
    "three_places/support/BTC.csv": "15cc180c0d0c09f46257d0fafa9485cf595b88f3ced9e37f64a0b53dc887c10a",
    "three_places/support/ETH.csv": "b2a8630296549a0271178d473138952e220f9bdcdae686791131942ef475c00e",
}
DAY = timedelta(days=1)


def require(value, message):
    if not value:
        raise ValueError(message)


def dates(first, last):
    return (first + DAY * k for k in range(1 + (last - first).days))


def holidays():
    closed = {date(2018, 12, 5), date(2025, 1, 9)}
    # NYSE Good Fridays for 2015 to 2026, inclusive.
    friday = [403, 325, 414, 330, 419, 410, 402, 415, 407, 329, 418, 403]
    for y, gf in enumerate(friday, 2015):
        closed.add(date(y, gf // 100, gf % 100))
        jan = date(y, 1, 1)
        if jan.weekday() != 5:
            closed.add(jan + DAY * int(jan.weekday() == 6))
        for m, weekday, which in [(1,0,3), (2,0,3), (5,0,-1), (9,0,1), (11,3,4)]:
            possible = [date(y, m, d) for d in range(1, calendar.monthrange(y, m)[1] + 1)
                        if date(y, m, d).weekday() == weekday]
            closed.add(possible[which - 1 if which > 0 else -1])
        for m, d in [(7,4),(12,25)] + ([(6,19)] if y >= 2022 else []):
            exact = date(y, m, d)
            closed.add(exact + DAY * {5:-1, 6:1}.get(exact.weekday(), 0))
    return closed


def read(path):
    p = LAB / path
    require(p.resolve() == p and p.is_file(), "Unexpected input path")
    raw = p.read_bytes()
    require(sha256(raw).hexdigest() == DIGEST[path], "File changed " + path)
    return raw.decode("ascii")


def rows(path, header):
    reader = csv.reader(StringIO(read(path)), strict=True)
    require(next(reader) == header.split(), "CSV schema " + path)
    return reader


def unpack_spy():
    table = rows(SPY, "Date COST EEM EFA GLD GOOGL IEF IWM JNJ JPM KO NVDA QQQ SPY WMT "
                      "XLB XLE XLF XLI XLK XLP XLU XLV XLY XOM")
    days = dates(date(2014,12,31), date(2026,7,17))
    closed = holidays()
    expected = [d for d in days if d.weekday() < 5 and d not in closed]
    require(len(expected) == 2902, "Session calendar")
    observed = {}
    for d, row in zip(expected, table, strict=True):
        require(len(row) == 25 and d.isoformat() == row[0], "Session mismatch " + str(d))
        x = D(row[13])
        require(x.is_finite() and x > 0, "Nonpositive SPY")
        observed[d] = x
    return observed


def unpack_coin(asset, source):
    for branch in ("prices", "support"):
        key = f"{branch}/{asset}.csv"
        require(source[key] == DIGEST["three_places/" + key], "Archive metadata " + key)
    tape = rows(f"three_places/prices/{asset}.csv", "date open high low close")
    backing = rows(f"three_places/support/{asset}.csv", "open_ms volume close_ms trades")
    observed = {}
    for d, p, b in zip(dates(date(2019,11,1), date(2026,11,30)), tape, backing, strict=True):
        require(p[0] == d.isoformat(), "Missing coin date " + str(d))
        opening, high, low, closing = map(D, p[1:])
        first, v, last, trades = b
        v = D(v)
        require(all(x.is_finite() and x > 0 for x in (opening, closing, high, low, v)), "Bad price or volume")
        require(low <= opening <= high and low <= closing <= high, "OHLC range")
        expected = (d - date(1970,1,1)).days * 86400000
        require(int(first) == expected and int(last) == expected + 86399999 and int(trades) > 0, "UTC clock")
        observed[d] = opening, closing, v
    require(len(observed) == 2587, "UTC calendar")
    return observed


class Market:
    """Store complete calendars in memory. No quotes leave this process."""
    def __init__(self):
        source = json.loads(read(COINS))["sources"]
        self.coin = {name: unpack_coin(name, source) for name in ("BTC", "ETH")}
        self.session = unpack_spy()
        self.months = {}
        self.mark = {}
        self.us = {}
        prev = date(2019,12,31)
        for d in dates(date(2020,1,1), date(2026,6,30)):
            m = d.isoformat()[:7]
            self.months.setdefault(m, []).append(d)
            if d in self.session:
                self.us.setdefault(m, []).append(d)
                prev = d
            require(d - prev <= 3 * DAY, "Stale session mark")
            self.mark[d] = {"SPY": self.session[prev],
                            **{a: self.coin[a][d][1] for a in self.coin}}
        require(len(self.mark) == 2373 and len(self.months) == len(self.us) == 78, "Study range")
        require(all(17 <= len(days) <= 23 for days in self.us.values()), "Monthly sessions")


if __name__ == "__main__":
    market = Market()
    print("Verified", len(market.session), "NYSE sessions,",
          [len(t) for t in market.coin.values()], "UTC bars,", len(market.mark), "marks")
