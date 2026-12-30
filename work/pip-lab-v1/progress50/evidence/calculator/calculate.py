"""Independent offline settlement replay. No picker code is loaded or executed."""

import argparse
import csv
import hashlib
import json
import re
import sys
from array import array
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D, ROUND_CEILING, getcontext
from pathlib import Path
from typing import NamedTuple

getcontext().prec = 55
HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
OLD = LAB / "teams" / "quantity_hold"
REFERENCE = LAB / "runs" / "brief29" / "margin" / "Lots.json"
TICKERS = tuple("BNB BTC ETH SOL TAO XRP ZEC".split())
START = datetime(2025, 7, 25, tzinfo=timezone.utc)
EPOCH = int(START.timestamp())
END = (datetime(2026, 12, 28, tzinfo=timezone.utc) - START).days * 24
SPAN = {"all": 168, "recent": 168 + 365 * 24}
MICROS = (0, 200, 310, 3100)
FROZEN_NOMINATIONS = "3fb75abb07f17a36e1e11271a20682714d2c054abcba83315323d19529cd5465"
BUY, SELL, STOP = D("1.001"), D(".999"), D(".85")
INITIAL, ZERO = D(8), D(0)
SCALE = D("1e12")
PINS = {
    "Source.json": "cbfd7b2870420b40fc079eb16d04e8252143f7e4c1f3a9230b67d4a543796f1e",
    "Signals.csv": "85d451948be65747bd437bcad0531daaf4fda6ef87f50b7741f7e84afed93742",
    "Rules.json": "92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e",
}


def stamp(hour):
    return (START + timedelta(hours=hour)).strftime("%Y-%m-%dT%H:%MZ")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_nominations(rows, original):
    """Require a decision for each slot, including explicit abstentions."""
    require(next(rows) == ["rule", "decision_utc", "symbol"], "bad nomination header")
    timeline = [stamp(h) for h in range(SPAN["all"], END, 6)]
    rules = {}
    for name, utc, symbol in rows:
        require(name == "original" or re.fullmatch(r"(?:costs|ideas|robustness)/[A-Za-z0-9_.-]+", name),
                "unexpected rule ID")
        picks = rules.setdefault(name, [])
        i = len(picks)
        require(i < len(timeline) and utc == timeline[i], "incomplete, reordered or duplicate nominations")
        require(not symbol or symbol in TICKERS, "unknown symbol")
        if not name.startswith("ideas/"):
            require((not symbol and name != "original") or symbol == original[i], "changed original ticker")
        picks.append(symbol)
    require(all(len(p) == len(timeline) for p in rules.values()), "short nominations")
    require(Counter(key.split("/")[0] for key in rules) ==
            {"original": 1, "costs": 8, "ideas": 8, "robustness": 8}, "expected 24 candidates and original")
    return rules


class Bar(NamedTuple):
    opening: D
    low: D
    close: D


class Tape:
    """Keep just three data columns, losslessly, in about 2 MB for all names."""
    def __init__(self, path):
        self.values = array("q", [0]) * (3 * END)
        previous = -1
        with path.open("r", encoding="ascii", newline="") as stream:
            rows = csv.reader(stream)
            require(next(rows) == "epoch,open,high,low,close,volume,turnover".split(","), "price schema")
            for epoch, *raw in rows:
                h, remainder = divmod(int(epoch) - EPOCH, 3600)
                require(remainder == 0 and previous < h < END and len(raw) == 6, "invalid bar or hour")
                previous = h
                prices = [D(field) for field in raw]
                if not all(x.is_finite() and x > ZERO for x in prices):
                    continue
                opening, high, low, close, _, _ = prices
                if not (low <= min(opening, close) <= max(opening, close) <= high):
                    continue
                for offset, x in enumerate((opening, low, close)):
                    n = x * SCALE
                    require(n == int(n), "price precision exceeds tape")
                    self.values[3 * h + offset] = int(n)

    def __getitem__(self, i):
        if 0 <= i < END and self.values[i * 3]:
            return Bar(*(D(x) / SCALE for x in self.values[3 * i:3 * i + 3]))
        return None


def inputs():
    for name, sha in PINS.items():
        require(digest(OLD / name) == sha, "archive changed: " + name)
    rules = json.loads((OLD / "Rules.json").read_text(encoding="ascii"))
    spec = {s: {key: D(x) for key, x in rule.items()} for s, rule in rules.items()}
    prices = json.loads((OLD / "Source.json").read_text(encoding="ascii"))
    require(tuple(sorted(spec)) == TICKERS and not prices["stopped"], "archive definition")
    tapes = {}
    for symbol in TICKERS:
        path = LAB / "venue_public" / (symbol + ".csv")
        require(digest(path) == prices["sha256"][symbol], "changed price file")
        tapes[symbol] = Tape(path)
        require(tapes[symbol].values.count(0) == 0, "incomplete frozen input")
    original = []
    with (OLD / "Signals.csv").open(encoding="ascii", newline="") as stream:
        for row, hour in zip(csv.DictReader(stream), range(SPAN["all"], END, 6), strict=True):
            require(row["decision_utc"] == stamp(hour) and row["symbol"] in ("", *TICKERS), "original signal")
            original.append(row["symbol"])
    require(len(original) == 2056, "unexpected calendar")
    return spec, tapes, original


def valid(rule, units, price):
    gross = price * units
    return (rule["minimum"] <= units <= rule["maximum"] and units % rule["step"] == 0
            and max(rule["quote_min"], rule["min_funds"]) <= gross <= rule["quote_max"])


def offer(rule, reference):
    return (reference * SELL // rule["tick"]) * rule["tick"]


def size(rule, raw, balance, fixed):
    ceiling = min(D(".62"), D(".82"), balance / 10)
    if fixed >= ceiling:
        return None
    tick = rule["tick"]
    price = (raw * BUY / tick).to_integral_value(rounding=ROUND_CEILING) * tick
    step = rule["step"]
    quantity = (ceiling - fixed) // (step * price * BUY) * step
    if (price * quantity < D(".42") or not valid(rule, quantity, price)
            or not valid(rule, quantity, offer(rule, STOP * price))):
        return None
    debit = price * quantity * BUY + fixed
    require(debit <= ceiling < debit + step * price * BUY, "quantity is not maximal")
    return quantity, price, debit


class Sale(NamedTuple):
    decision: int
    symbol: str
    entry: int
    exit: int
    reason: str
    units: D
    buy: D
    sale: D
    debit: D
    credit: D
    net: D
    settled: D


def liquidate(tape, rule, hour, symbol, order, fixed, cash, until):
    """Return no sale on the first missing bar or untradeable exit."""
    units, buy, debit = order
    entry = hour + 1
    threshold = buy * STOP
    deadline = until if until is not None else entry + 24
    for h in range(entry, deadline + 1):
        bar = tape[h]
        if bar is None:
            return None
        if h == deadline:
            ref, reason = bar.opening, "time"
            break
        if until is None and bar.low <= threshold:
            ref, reason = min(threshold, bar.opening), "stop"
            break
    sale = offer(rule, ref)
    if not valid(rule, units, sale):
        return None
    credit = units * sale * SELL - fixed
    net = credit - debit
    return Sale(hour, symbol, entry, h, reason, units, buy, sale, debit, credit, net, cash + net)


def settle(picks, start, end, rules, tapes, fixed, passive=False):
    cash = INITIAL
    records, count = [], Counter()
    for i, symbol in enumerate(picks):
        d = start + 6 * i
        require(d < end, "review outside account")
        if not symbol:
            count["abstain"] += 1
            continue
        if records and d <= records[-1].exit:
            count["busy"] += 1
            continue
        if not passive and d + 25 >= end:
            count["late"] += 1
            continue
        tape, rule = tapes[symbol], rules[symbol]
        if tape[d - 1] is None or not size(rule, tape[d - 1].close, cash, fixed):
            count["failed_close"] += 1
            continue
        if tape[d + 1] is None:
            count["missing_entry"] += 1
            continue
        order = size(rule, tape[d + 1].opening, cash, fixed)
        if not order:
            count["failed_open"] += 1
            continue
        sale = liquidate(tape, rule, d, symbol, order, fixed, cash, end - 1 if passive else None)
        if sale is None:
            count["unresolved"] += 1
            count["outstanding_debit"] = order[2]
            break
        cash = sale.settled
        records.append(sale)
    return records, count


def verify(records, expected):
    """Compare all twelve fields, including time and amount of each closed sale."""
    for sale, ref in zip(records, expected, strict=True):
        observed = (stamp(sale.decision), sale.symbol, stamp(sale.entry), stamp(sale.exit), *sale[4:])
        require(observed == (*ref[:5], *map(D, ref[5:])), f"original trade mismatch at {observed[0]}")
    return len(records)


def summarize(name, span, micro, records, skips, passive):
    monthly = {}
    for d in range(SPAN[span], END, 24):
        month = stamp(d)[:7]
        monthly.setdefault(month, Counter())["days"] += 1
    visits, gains = Counter(), Counter()
    peak = cash = INITIAL
    drawdown = best = ZERO
    for sale in records:
        cash += sale.net
        require(cash == sale.settled, "settlement discrepancy")
        peak = max(peak, cash)
        drawdown = max(drawdown, peak - cash)
        best = max(best, sale.net)
        visits[sale.symbol] += 1
        gains[sale.symbol] += sale.net
        month = monthly[stamp(sale.exit)[:7]]
        monthly[stamp(sale.entry)[:7]]["paid"] += sale.debit
        month["released"] += sale.debit
        month["received"] += sale.credit
        month["sales"] += 1
        month["net"] += sale.net
    winner = max((s for s in sorted(gains) if gains[s] > 0), key=gains.get, default="")
    complete = not skips["unresolved"]
    require(sum(m["net"] for m in monthly.values()) == cash - INITIAL, "monthly discrepancy")
    n = len(records)
    row = dict(rule=name, span=span, micro=micro, sales=n, cash=cash if complete else None,
               no_best=cash - best if complete else None,
               no_asset=cash - gains[winner] if complete else None,
               drawdown=drawdown, positive=sum(s.net > 0 for s in records),
               stops=sum(s.reason == "stop" for s in records), passive=passive,
               cash_benchmark=INITIAL, unresolved=skips["unresolved"],
               outstanding_debit=skips["outstanding_debit"], missing_entry=skips["missing_entry"],
               assets=len(visits), repeats=n - len(visits),
               repeated_assets=sum(v > 1 for v in visits.values()),
               months=len(monthly), full_months=len(monthly) - 1,
               months_with_sales=sum(m["sales"] > 0 for m in monthly.values()),
               positive_months=sum(m["net"] > 0 for m in monthly.values()),
               losing_months=sum(m["net"] < 0 for m in monthly.values()),
               best_sale=best, best_asset=winner, asset_net=gains[winner], peak=peak,
               abstain=skips["abstain"], busy=skips["busy"], late=skips["late"],
               failed_close=skips["failed_close"], failed_open=skips["failed_open"],
               closed_net=cash - INITIAL)
    for s in TICKERS:
        row[s + "_sales"] = visits[s]
        row[s + "_net"] = gains[s]
    if complete:
        require(n + sum(skips.values()) == (END - SPAN[span]) // 6, "review accounting")
    if complete and passive is not None:
        for metric in ("cash", "no_best", "no_asset"):
            row[metric + "_beats_cash"] = int(row[metric] > INITIAL)
            row[metric + "_beats_passive"] = int(row[metric] > passive)
    else:
        for metric in ("cash", "no_best", "no_asset"):
            row[metric + "_beats_cash"] = row[metric + "_beats_passive"] = None
    detail = []
    balance = free = INITIAL
    open_debit = ZERO
    for month, m in monthly.items():
        balance += m["net"]
        open_debit += m["paid"] - m["released"]
        free += m["received"] - m["paid"]
        require(ZERO <= open_debit <= D(".62") and free == balance - open_debit,
                "monthly cash reconciliation")
        detail.append(dict(rule=name, span=span, micro=micro, month=month, days=m["days"],
                           partial=int(month == "2026-12"), sales=m["sales"], closed_net=m["net"],
                           start_plus_closed_net=balance, paid=m["paid"], received=m["received"],
                           open_debit=open_debit if complete else None,
                           cash=free if complete else None, account_resolved=int(complete)))
    require(open_debit == 0 and free == cash, "terminal cash reconciliation")
    return row, detail


def reasons(row):
    if row["unresolved"] or row["cash"] is None or row["passive"] is None:
        return ["incomplete"]
    fail = []
    if row["cash"] <= INITIAL:
        fail.append("cash")
    if row["cash"] <= row["passive"]:
        fail.append("passive")
    if row["span"] == "all":
        if row["sales"] < 100:
            fail.append("sales")
        if row["no_best"] <= INITIAL:
            fail.append("no_best")
        if row["no_asset"] <= INITIAL:
            fail.append("no_asset")
    return fail


def prepared(value):
    if isinstance(value, D):
        return format(value.normalize(), "f")
    return value


def export(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: prepared(v) for key, v in row.items()})


def main():
    require(sys.version_info[:2] == (3, 12), "use Python 3.12")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nominations", type=Path, help="sealed original plus 24 ordered nomination series")
    args = parser.parse_args()
    spec, tapes, original = inputs()
    rules = {"original": original}
    if args.nominations:
        require(digest(args.nominations) == FROZEN_NOMINATIONS, "unexpected nomination digest")
        with args.nominations.open("r", encoding="utf-8-sig", newline="") as stream:
            rules = read_nominations(csv.reader(stream), original)
    refs = json.loads(REFERENCE.read_text(encoding="ascii"))
    checks = dict(original_fields_per_sale=12, verified_price_files=len(tapes),
                  verified_hours_per_file=END, nominations_per_rule=len(original),
                  rules=len(rules), original_sales_matched=0, passive_sales_matched=0,
                  calculator_sha256=digest(Path(__file__)), reference_sha256=digest(REFERENCE),
                  nominations_sha256=digest(args.nominations) if args.nominations else PINS["Signals.csv"])
    balances = {}
    for span, start in SPAN.items():
        for micro in MICROS:
            records, _ = settle(["SOL"], start, END, spec, tapes, D(micro) / 1000000, passive=True)
            if span == "all":
                checks["passive_sales_matched"] += verify(records, refs[str(micro)]["passive"])
            balances[span, micro] = records[0].settled if records else None
    accounts, months = [], []
    for name, picks in rules.items():
        group = []
        for span, start in SPAN.items():
            for micro in MICROS:
                selected = picks[(start - SPAN["all"]) // 6:]
                records, skips = settle(selected, start, END, spec, tapes, D(micro) / 1000000)
                if name == "original" and span == "all":
                    checks["original_sales_matched"] += verify(records, refs[str(micro)]["active"])
                row, detail = summarize(name, span, micro, records, skips, balances[span, micro])
                row["required"] = int(micro in (0, 200))
                row["failed_checks"] = "|".join(reasons(row))
                group.append(row)
                months.extend(detail)
        passed = int(all(not row["failed_checks"] for row in group if row["required"]))
        for row in group:
            row["rule_pass"] = passed
        accounts.extend(group)
    checks.update(accounts=len(accounts), account_months=len(months),
                  screen_passes=sum(row["rule_pass"] for row in accounts if row["span"] == "all"
                                    and row["micro"] == 0))
    output = "Accounts" if args.nominations else "Original"
    export(HERE / (output + ".csv"), accounts)
    export(HERE / (output + "Monthly.csv"), months)
    checks["accounts_sha256"] = digest(HERE / (output + ".csv"))
    checks["months_sha256"] = digest(HERE / (output + "Monthly.csv"))
    (HERE / (output + "Checks.json")).write_text(json.dumps(checks, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(checks, indent=2))


if __name__ == "__main__":
    main()
