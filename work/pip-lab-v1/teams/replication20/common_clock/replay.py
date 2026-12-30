"""PIP-161. Replay only the locally released BTC candles, using integer money."""
from __future__ import annotations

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
SOURCE = HERE.parents[1] / "vibe_cross"
RELEASE = "b243fd2109d660f588b629d6d55adffc9fc470bf5c14dc1ed075ce1df314d024"
FREEZE = "9ec7d6df568ec5338e79d04d8c78d505faa6524e9297ad7feb755df2ab6844fc"
FIRST, START, LAST = date(2023, 11, 1), date(2024, 1, 1), date(2026, 11, 30)
DAY = timedelta(days=1)
INITIAL, STAKE, LIMIT, MINIMUM = 8_000_000, 620_000, 820_000, 5_000_000
FEES = {"standard": (20, 3100), "stress": (50, 6200)}
SCALE = 10**10  # eight decimal prices plus two places for the exact 85% threshold


def require(test, message):
    if not test:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def load_source():
    lock = (HERE.parent / "Freeze.json").read_bytes()
    require(digest(lock) == FREEZE, "PIP-161 freeze mismatch")
    manifest = json.loads(lock)
    require(digest((HERE.parent / "Plan.md").read_bytes()) == manifest["plan_sha256"], "Changed plan")
    raw = {name: (SOURCE / name).read_bytes() for name in
           ("Release.json", "Prices.csv", "Trades.csv", "Daily.csv", "Summary.json", "Plan.md", "README.md")}
    require({k: digest(v) for k,v in raw.items()} == manifest["PIP-153"], "Changed PIP-153 source")
    require(digest(raw["Release.json"]) == RELEASE, "Original release has changed")
    listed = json.loads(raw["Release.json"])["files"]
    for name in ("Prices.csv", "Trades.csv", "Daily.csv", "Summary.json"):
        require(digest(raw[name]) == listed[name], f"Original release mismatch for {name}")
    return raw


def records(raw):
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))


class Bar(NamedTuple):
    day: date
    op: int
    high: int
    low: int
    close: int


def ticks(value):
    whole, frac = value.split(".")
    require(whole.isdecimal() and frac.isdecimal() and len(frac) == 8, "Invalid decimal quote")
    return (int(whole) * 10**8 + int(frac)) * 100


def price(value):
    return f"{value // SCALE}.{value % SCALE:010d}"


def candles(raw):
    bars = []
    for i, row in enumerate(records(raw)):
        require(list(row) == ["date", "open", "high", "low", "close"], "Unexpected price fields")
        day = date.fromisoformat(row["date"])
        require(day == FIRST + i * DAY, f"Missing, duplicated or reordered day at {FIRST + i * DAY}")
        b = Bar(day, *(ticks(row[k]) for k in ("open", "high", "low", "close")))
        require(0 < b.low <= min(b.op, b.close) <= max(b.op, b.close) <= b.high, f"Invalid OHLC {day}")
        bars.append(b)
    require(len(bars) == (LAST - FIRST).days + 1 and bars[-1].day == LAST, "Incomplete price history")
    return bars


def signal(bars, i):
    # Indicator at open i excludes today's entire candle.
    def distance(j):
        return 5 * sum(b.close for b in bars[j-20:j]) - 2 * sum(b.close for b in bars[j-50:j])
    require(51 <= i <= len(bars), "Insufficient prior closes")
    prev, now = distance(i-1), distance(i)
    return "up" if prev <= 0 < now else "down" if prev >= 0 > now else "flat"


def amounts(entry, sale, case):
    bp, fixed = FEES[case]
    gross = STAKE * sale // entry
    after_rate = STAKE * sale * (10_000 - bp)**2 // (entry * 10_000**2)
    return gross, after_rate, after_rate - STAKE - 2 * fixed


def can_enter(balance, case):
    return STAKE + 2 * FEES[case][1] <= min(LIMIT, balance // 10)


def exit_terms(b, rule, entry, carried, action, final):
    if rule == "sma":
        threshold = entry * 85 // 100
        if carried:
            if b.op < threshold:
                return "gap", "open", b.op
            if b.op == threshold:
                return "stop", "open", b.op
            if action == "down":
                return "cross", "open", b.op
        if b.low <= threshold:
            return "stop", "day", threshold
    if final:
        return "end", "close", b.close
    return None


def replay(bars, start, end, case, rule):
    bp, fixed = FEES[case]
    reserve = STAKE + 2 * fixed
    settled, position = INITIAL, None
    trades, daily = [], []
    for i in range((start - FIRST).days, (end - FIRST).days + 1):
        b = bars[i]
        carried = position is not None
        action = signal(bars, i) if rule == "sma" else "flat"
        request = action == "up" if rule == "sma" else b.day == start
        bought = denied = blocked = 0
        if request:
            if carried:
                blocked = 1
            elif not can_enter(settled, case):
                denied = 1
            else:
                bought = 1
                position = (b.day, b.op, settled)

        reason, phase = "none", "none"
        if position is not None:
            opening, entry, base = position
            terms = exit_terms(b, rule, entry, carried, action, b.day == end)
            if terms:
                reason, phase, sale = terms
                gross, after_rate, net = amounts(entry, sale, case)
                settled += net
                trades.append(dict(
                    case=case, rule=rule, entry_date=str(opening), exit_date=str(b.day),
                    reason=reason, exit_phase=phase, entry_price=price(entry), exit_price=price(sale),
                    net=net, exposed_days=(b.day-opening).days+1, balance_before=base, balance_after=settled,
                    permitted=min(LIMIT, base//10), reserved=reserve, gross_sale=gross, after_rate=after_rate,
                    fixed_both=2*fixed, cost=gross-after_rate+2*fixed, price_breach=int(100*sale < 85*entry),
                    net_breach=int(net < -STAKE * 15 // 100), below_min_buy=int(STAKE < MINIMUM),
                    below_min_sale=int(STAKE*sale < MINIMUM*entry)))
                position = None
        held = int(position is not None)
        equity = settled + (amounts(position[1], b.close, case)[2] if held else 0)
        daily.append(dict(
            year=b.day.year, case=case, rule=rule, date=str(b.day), signal=action, entry=bought,
            exit=reason, equity=equity, settled=settled, exit_phase=phase, exposed=int(carried or bought),
            held_at_close=held, reserved=reserve*held, free_cash=settled-reserve*held, denied=denied,
            blocked=blocked, down_flat=int(action == "down" and not carried)))
    require(position is None, "Unpriced final lot")
    require(sum(d["entry"] for d in daily) == len(trades), "Missing sale")
    require(all(t1["exit_date"] < t2["entry_date"] for t1,t2 in zip(trades,trades[1:])), "Overlap")
    require(sum(d["exposed"] for d in daily) == sum(t["exposed_days"] for t in trades), "Exposure mismatch")
    require(min(d["free_cash"] for d in daily) >= 0, "Unfunded lot")
    require(settled == INITIAL + sum(t["net"] for t in trades), "Balance mismatch")
    return daily, trades


def check_reset(bars, raw):
    daily, trades = [], []
    for y in (2024, 2025, 2026):
        for case in FEES:
            for rule in ("sma", "hold"):
                series, lots = replay(bars, date(y,1,1), min(LAST, date(y,12,31)), case, rule)
                daily.extend(series)
                trades.extend(dict(year=y, **t) for t in lots)
    for name, rows in (("Daily.csv", daily), ("Trades.csv", trades)):
        original = records(raw[name])
        require(len(rows) == len(original), "Wrong reset count " + name)
        for i,(prior, rebuilt) in enumerate(zip(original, rows), 2):
            for key, value in prior.items():
                require(str(rebuilt[key]) == value, f"{name} row {i} {key}: {rebuilt[key]} vs {value}")
    return {"daily_checked": len(daily), "trades_checked": len(trades)}


def csv_bytes(rows):
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode()


def calculate():
    require(sys.version_info[:2] == (3,12), "Use Python 3.12")
    raw = load_source()
    bars = candles(raw["Prices.csv"])
    prior = check_reset(bars, raw)
    lines, ledger = [], []
    for case in FEES:
        for rule in ("sma", "hold"):
            series, lots = replay(bars, START, LAST, case, rule)
            lines.extend(series)
            ledger.extend(lots)
    return lines, ledger, prior, bars, raw


if __name__ == "__main__":
    rows, lots, prior, bars, raw = calculate()
    for name, data in (("Daily.csv", rows), ("Trades.csv", lots)):
        (HERE / name).write_bytes(csv_bytes(data))
    print(prior, len(rows), len(lots))
