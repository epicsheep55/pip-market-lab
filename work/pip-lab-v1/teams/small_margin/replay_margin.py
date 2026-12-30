"""Frozen nominations, historical public hourly bars, no external or live inputs."""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal as D, InvalidOperation, getcontext
from pathlib import Path
from typing import NamedTuple

getcontext().prec = 60
HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
ORIGINAL = HERE.parent / "quantity_hold"
PLAN = LAB / "runs/brief29/margin/Plan.md"
NAMES = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
FEES = (0, 100, 130, 140, 200, 310, 3100, 6200)
HOUR = 3600
START = int(datetime(2025, 8, 1, tzinfo=UTC).timestamp())
END = int(datetime(2026, 12, 28, tzinfo=UTC).timestamp())
FIRST = START - 168 * HOUR
BUY, SELL, STRESS = D("1.001"), D(".999"), D(".85")
INITIAL = D(8)
FIELDS = "decision_utc symbol entry_utc exit_utc reason units buy sale debit credit net settled".split()
RELEASE_SHA = "53a68e99c1f5601e78de8a2b71d857c75d30a2de04365ca4f43abd4930436cf3"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def stamp(epoch):
    return datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m-%dT%H:%MZ")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_csv(path):
    with path.open(encoding="ascii", newline="") as fp:
        yield from csv.reader(fp, strict=True)


class Bar(NamedTuple):
    opening: D
    low: D
    close: D


def read_prices(path):
    rows = read_csv(path)
    require(next(rows) == "epoch open high low close volume turnover".split(), path)
    bars = {}
    latest = FIRST - HOUR
    invalid = []
    for row in rows:
        require(len(row) == 7 and row[0].isdigit(), (path, row))
        instant = int(row[0])
        require(latest < instant < END and instant % HOUR == 0, (path, instant))
        latest = instant
        try:
            numbers = [D(s) for s in row[1:]]
            opening, high, low, close, _, _ = numbers
            if (all(p.is_finite() and p > 0 for p in numbers)
                    and low <= min(opening, close) <= max(opening, close) <= high):
                bars[instant] = Bar(opening, low, close)
                continue
        except InvalidOperation:
            pass
        invalid.append(instant)
    absent = sorted(set(range(FIRST, END, HOUR)) - bars.keys() - set(invalid))
    return bars, dict(valid=len(bars), invalid=list(map(stamp, invalid)), absent=list(map(stamp, absent)))


def load():
    release = ORIGINAL / "Release.json"
    require(digest(release) == RELEASE_SHA, "Source receipt has changed")
    prior = json.loads(release.read_bytes())["files"]
    hashes = {"teams/quantity_hold/Release.json": RELEASE_SHA}
    for filename in ("Plan.md", "Rules.json", "Signals.csv", "Source.json"):
        file = ORIGINAL / filename
        key = file.relative_to(LAB).as_posix()
        hashes[key] = digest(file)
        require(hashes[key] == prior[key], key)
    hashes[PLAN.relative_to(LAB).as_posix()] = digest(PLAN)
    source = json.loads((ORIGINAL / "Source.json").read_bytes())
    rules = {symbol: {key: D(val) for key, val in rule.items()}
             for symbol, rule in json.loads((ORIGINAL / "Rules.json").read_bytes()).items()}
    require(sorted(rules) == sorted(source["sha256"]) == list(NAMES) and not source["stopped"], "Source scope")
    prices, coverage = {}, {}
    for symbol in NAMES:
        file = LAB / "venue_public" / (symbol + ".csv")
        key = file.relative_to(LAB).as_posix()
        hashes[key] = digest(file)
        require(hashes[key] == source["sha256"][symbol], key)
        prices[symbol], coverage[symbol] = read_prices(file)

    rows = read_csv(ORIGINAL / "Signals.csv")
    require(next(rows) == "decision_utc symbol regime rising".split(), "Signal header")
    calendar = []
    # A review needs 168 completed hours across the entire fixed panel.
    complete = set.intersection(*(set(series) for series in prices.values()))
    for epoch, row in zip(range(START, END, 6 * HOUR), rows, strict=True):
        when, name, regime, rising = row
        require(when == stamp(epoch) and (not name or name in prices), row)
        available = all(hour in complete for hour in range(epoch - 168 * HOUR, epoch, HOUR))
        calendar.append((epoch, name, available))
    return rules, prices, calendar, coverage, hashes


def refusal(rule, qty, price):
    if qty < rule["minimum"] or qty > rule["maximum"] or qty % rule["step"]:
        return "base"
    gross = qty * price
    if gross < rule["min_funds"] or not rule["quote_min"] <= gross <= rule["quote_max"]:
        return "quote"
    return None


def sale_tick(rule, ref):
    return (ref * SELL // rule["tick"]) * rule["tick"]


class Purchase(NamedTuple):
    price: D
    units: D
    debit: D


def size(rule, reference, balance, charge):
    cap = min(D(".62"), balance / 10, D(".82"))
    tick = rule["tick"]
    adverse = reference * BUY
    price = ((adverse // tick) + bool(adverse % tick)) * tick
    if cap - charge < D(".42") * BUY:
        return "budget"
    steps = (cap - charge) // (rule["step"] * price * BUY)
    units = steps * rule["step"]
    principal = units * price
    debit = principal * BUY + charge
    require(debit <= cap < debit + rule["step"] * price * BUY, "Quantity is not maximal")
    if principal < D(".42"):
        return "floor"
    reason = refusal(rule, units, price)
    if reason:
        return reason
    reason = refusal(rule, units, sale_tick(rule, price * STRESS))
    if reason:
        return "stress_" + reason
    return Purchase(price, units, debit)


def seek_sale(rule, series, purchase, entry, passive):
    limit = END - HOUR if passive else entry + 24 * HOUR
    barrier = purchase.price * STRESS
    for hour in range(entry, limit + HOUR, HOUR):
        if hour not in series:
            return hour, "missing", None
        bar = series[hour]
        if hour == limit:
            reason, ref = "time", bar.opening
        elif not passive and bar.low <= barrier:
            reason, ref = "stop", min(barrier, bar.opening)
        else:
            continue
        price = sale_tick(rule, ref)
        failed = refusal(rule, purchase.units, price)
        return (hour, failed, None) if failed else (hour, reason, price)


def replay(rules, prices, calendar, micros, passive=False):
    fee = D(micros).scaleb(-6)
    cash = INITIAL
    last = START - HOUR
    sales, decisions = [], []
    counts = Counter(dict.fromkeys(("reviews", "signals", "busy", "late", "abstain", "missed_history",
                                    "missed_entry", "rejected_close", "rejected_open", "wins", "stops"), 0))
    unresolved = None
    for decision, symbol, available in ([(START, "SOL", True)] if passive else calendar):
        counts["reviews"] += 1
        item = [stamp(decision), symbol]
        decisions.append(item)
        if not available:
            counts["missed_history"] += 1
            item.append("missed_history")
            continue
        if not symbol:
            counts["abstain"] += 1
            item.append("abstain")
            continue
        counts["signals"] += 1
        entry = decision + HOUR
        if decision <= last:
            counts["busy"] += 1
            item.append("busy")
            continue
        if entry + 24 * HOUR >= END and not passive:
            counts["late"] += 1
            item.append("late")
            continue
        series, rule = prices[symbol], rules[symbol]
        if decision - HOUR not in series:
            counts["missed_history"] += 1
            item.append("missed_history")
            continue
        close = size(rule, series[decision - HOUR].close, cash, fee)
        if isinstance(close, str):
            counts["rejected_close"] += 1
            item.extend(["rejected_close", close])
            continue
        if entry not in series:
            counts["missed_entry"] += 1
            item.append("missed_entry")
            continue
        order = size(rule, series[entry].opening, cash, fee)
        if isinstance(order, str):
            counts["rejected_open"] += 1
            item.extend(["rejected_open", order])
            continue
        cash -= order.debit
        last, why, sell = seek_sale(rule, series, order, entry, passive)
        if sell is None:
            item.extend(["unresolved", why])
            unresolved = dict(hour=stamp(last), symbol=symbol, reason=why, debit=order.debit,
                              units=order.units, uninvested=cash)
            break
        credit = order.units * sell * SELL - fee
        cash += credit
        net = credit - order.debit
        counts["wins"] += int(net > 0)
        counts["stops"] += int(why == "stop")
        sales.append([*item, stamp(entry), stamp(last), why, order.units, order.price, sell, order.debit,
                      credit, net, cash])
        item.append("sold")
    complete = unresolved is None and (not passive or bool(sales))
    best = max((s for s in sales if s[10] > 0), key=lambda s: s[10], default=None)
    require(not complete or cash == INITIAL + sum(s[10] for s in sales), "Cash mismatch")
    return dict(sales=sales, count=len(sales), cash=cash if complete else None,
                net=cash - INITIAL if complete else None, counts=dict(counts), unresolved=unresolved,
                best_gain=best[10] if best else None, best_decision=best[0:2] if best else None,
                without_best=cash - best[10] if complete and best else None), decisions


def compare_quantities(case, zero):
    def entries(account):
        return {(s[2], s[1]): s[5] for s in account["sales"]}
    base, actual = entries(zero), entries(case)
    retained = base.keys() & actual.keys()
    case.update(retained=len(retained), resized=sum(base[k] != actual[k] for k in retained),
                dropped=sorted(base.keys() - actual.keys()), added=sorted(actual.keys() - base.keys()))


def encode(obj):
    return json.dumps(obj, default=lambda n: format(n, "f"), separators=(",", ":"), ensure_ascii=True)


def compute():
    require(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "Use Python 3.12 -B")
    rules, prices, calendar, coverage, sources = load()
    cases, audits = {}, {}
    for micros in FEES:
        case, decisions = replay(rules, prices, calendar, micros)
        case["sol"], _ = replay(rules, prices, calendar, micros, passive=True)
        cases[str(micros)] = case
        compare_quantities(case, cases["0"])
        compare_quantities(case["sol"], cases["0"]["sol"])
        audits[str(micros)] = decisions
        case["decisions_sha256"] = hashlib.sha256(encode(decisions).encode("ascii")).hexdigest()
    zero = cases["0"]
    require(zero["count"] == 266 and zero["net"] is not None, "Control not fully resolved")
    return dict(start_utc=stamp(START), end_exclusive_utc=stamp(END), sources=sources,
                coverage=coverage, initial=INITIAL, fixed_units_per_side=zero["net"] / 532,
                fields=FIELDS, cases=cases, python=sys.version.split()[0], code_sha256=digest(Path(__file__))), audits


if __name__ == "__main__":
    result, _ = compute()
    for fee, case in result["cases"].items():
        print(fee, case["cash"], case["count"], case["retained"], case["resized"],
              case["without_best"], case["sol"]["cash"], case["counts"])
    print("Unchanged quantities only", result["fixed_units_per_side"])
    text = encode(result) + "\n"
    final = HERE / "Result.json"
    if final.exists():
        require(final.read_bytes() == text.encode("ascii"), "Existing result differs. Preserve the original.")
    else:
        final.write_bytes(text.encode("ascii"))
