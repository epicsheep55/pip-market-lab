"""Offline dynamic rankings and settlement. Only the independent archive and lot helpers are reused."""
import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal as D
from pathlib import Path
from statistics import fmean
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parents[1] / "calculator"
sys.path.insert(0, str(PRIOR))
import calculate as c
from calculate import require, digest
from transfer import verify as archive

P50 = HERE.parents[2]
PINS = {
    P50 / "affordable/Plan.md": "fd808770dce601cddbcb61debe526c2d94e2daae5e45455856d061758d93cb2a",
    PRIOR / "calculate.py": "d38533c0a0f9205b54d2cee8368db5e5f59d42d728678cb1c36a5f2158bf2e68",
    PRIOR / "transfer/verify.py": "f60ca6b7646e098a8d6f5dad47230f8b8cf6acd142d8400f0f29c457b1b79874",
    PRIOR / "Accounts.csv": "2437ef57908e45af0db6ff570503c0196d174f3b24122a7ffd9f243eddd1a934",
    PRIOR / "transfer/Accounts.csv": "795da712fc9d480432eb69793b22c4ab937593ce3d90c6647dad5afeb213fb22",
}
PERIODS = {"early": (168, archive.SPLIT), "later": (168, c.END), "recent": (c.SPAN["recent"], c.END)}
VARIANTS = ("usual", "size", "rotate", "both")
FEES = (0, 200, 310, 3100)
PRIMARY = ("busy", "late", "no_rank", "exhausted", "weekly_fail", "close_fail", "open_fail",
           "missing", "unresolved", "executed")


def get_inputs():
    for path, pin in PINS.items():
        require(digest(path) == pin, "changed input " + path.name)
    for name in ("Source.json", "Rules.json"):
        require(digest(c.OLD / name) == c.PINS[name], "changed original input")
    sources = json.loads((c.OLD / "Source.json").read_bytes())
    rules = json.loads((c.OLD / "Rules.json").read_bytes())
    specs = {s: {key: D(x) for key, x in rule.items()} for s, rule in rules.items()}
    require(tuple(sorted(specs)) == c.TICKERS and not sources["stopped"], "original input")
    local = {}
    for s in c.TICKERS:
        path = c.LAB / "venue_public" / (s + ".csv")
        require(digest(path) == sources["sha256"][s], "changed local prices")
        local[s] = c.Tape(path)
        require(local[s].values.count(0) == 0, "missing local price")
    return specs, {"early": archive.archive(), "later": local, "recent": local}


def stamp(period, h):
    t0 = archive.T0 if period == "early" else c.EPOCH
    return datetime.fromtimestamp(t0 + 3600 * h, timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def ordered(hist):
    require(tuple(hist) == c.TICKERS and all(len(prices) == 168 for prices in hist.values()), "history")
    gain = {s: values[-1] / values[-25] - 1 for s, values in hist.items()}
    rising = sum(x > 0 for x in gain.values())
    if rising >= 5:
        return "up", sorted((s for s, x in gain.items() if x > 0 and hist[s][-1] > hist[s][-7]),
                            key=lambda s: (-gain[s], s))
    if rising >= 3:
        return "flat", []
    lows = []
    for s, values in hist.items():
        x = values[-24:]
        centre = fmean(x)
        width = math.sqrt(fmean((v - centre) ** 2 for v in x))
        if width:
            z = (x[-1] - centre) / width
            dx = [b - a for a, b in zip(x[-15:-1], x[-14:], strict=True)]
            norm = sum(map(abs, dx))
            if z < -1.75 and norm > 0 and sum(x for x in dx if x > 0) / norm < .4:
                lows.append((z, s))
    return "down", [s for _, s in sorted(lows)]


def weekly(values):
    return values[-1] / values[0] > max(b / a for a, b in zip(values[:-1], values[1:], strict=True))


class Candidate(NamedTuple):
    symbol: str
    close: D
    weekly_ok: bool


def build(tape, start, end):
    require(start >= 168 and (end - start) % 6 == 0, "calendar")
    data = {}
    for s in c.TICKERS:
        series = []
        for h in range(start - 168, end):
            bar = tape[s][h]
            require(bar is not None and bar.close.is_finite() and bar.close > 0, "missing hourly input")
            series.append(float(bar.close))
        data[s] = tuple(series)
    reviews = []
    for d in range(start, end, 6):
        offset = d - start
        hist = {s: values[offset:offset + 168] for s, values in data.items()}
        direction, symbols = ordered(hist)
        options = tuple(Candidate(s, tape[s][d - 1].close, weekly(hist[s])) for s in symbols)
        reviews.append((d, direction, options))
    return reviews


def select(options, strategy, balance, last, fixed, rules, reasons):
    for item in options:
        if strategy in ("rotate", "both") and item.symbol == last:
            reasons["rotate_skip", item.symbol] += 1
            continue
        if strategy in ("size", "both") and not c.size(rules[item.symbol], item.close, balance, fixed):
            reasons["size_skip", item.symbol] += 1
            continue
        return item
    return None


def chronological(reviews, end, strategy, fixed, rules, tape):
    cash = D(8)
    sales, labels, reasons = [], Counter(), Counter()
    for d, direction, options in reviews:
        if sales and d <= sales[-1].exit:
            labels["busy"] += 1
            continue
        if d + 25 >= end:
            labels["late"] += 1
            continue
        if not options:
            labels["no_rank"] += 1
            continue
        last = sales[-1].symbol if sales else None
        item = select(options, strategy, cash, last, fixed, rules, reasons)
        if item is None:
            labels["exhausted"] += 1
            continue
        symbol, close, qualifies = item
        alt = symbol != options[0].symbol
        labels["selected"] += 1
        labels["rerouted"] += int(alt)
        if not qualifies:
            labels["weekly_fail"] += 1
            reasons["weekly_fail", symbol] += 1
            continue
        if not c.size(rules[symbol], close, cash, fixed):
            labels["close_fail"] += 1
            reasons["close_fail", symbol] += 1
            continue
        opened = tape[symbol][d + 1]
        if opened is None:
            labels["missing"] += 1
            reasons["missing", symbol] += 1
            continue
        order = c.size(rules[symbol], opened.opening, cash, fixed)
        if order is None:
            labels["open_fail"] += 1
            reasons["open_fail", symbol] += 1
            continue
        sale = c.liquidate(tape[symbol], rules[symbol], d, symbol, order, fixed, cash, None)
        if sale is None:
            labels["unresolved"] += 1
            labels["outstanding_debit"] = order[2]
            break
        require(strategy not in ("rotate", "both") or last != symbol, "rotation violation")
        sales.append(sale)
        cash = sale.settled
        labels["executed"] += 1
        labels["alternate_sales"] += int(alt)
        labels["repeat_sales"] += int(last == symbol)
        labels[direction + "_sales"] += 1
    return sales, labels, reasons


def passive(period, tape, rules, fixed):
    start, end = PERIODS[period]
    records, skipped = c.settle(["SOL"], start, end, rules, tape, fixed, passive=True)
    require(not skipped and len(records) == 1 and records[0].exit == end - 1, "invalid SOL benchmark")
    return records[0].settled


def summarize(period, name, fee, hold, records, labels, reasons, tape):
    start, end = PERIODS[period]
    require(labels["missing"] == labels["unresolved"] == 0, "incomplete account")
    require(sum(labels[k] for k in PRIMARY) == (end - start) // 6, "review mismatch")
    peak = cash = D(8)
    high_loss = best = commission = adjustment = principal = paid = received = D(0)
    counts, by_asset = Counter(), Counter()
    for t in records:
        cash += t.net
        require(cash == t.settled, "inconsistent settlement")
        peak = max(cash, peak)
        high_loss = max(high_loss, peak - cash)
        best = max(best, t.net)
        counts[t.symbol] += 1
        by_asset[t.symbol] += t.net
        paid += t.debit
        received += t.credit
        principal += t.units * t.buy
        commission += D(".001") * t.units * (t.buy + t.sale)
        raw_entry, raw_exit = tape[t.symbol][t.entry].opening, tape[t.symbol][t.exit].opening
        if t.reason == "stop":
            raw_exit = min(raw_exit, D(".85") * t.buy)
        adjustment += t.units * (t.buy - raw_entry + raw_exit - t.sale)
    top = max((s for s in sorted(by_asset) if by_asset[s] > 0), key=by_asset.get, default="")
    fixed = D(fee) * 2 * len(records) / 1000000
    require(cash == 8 + received - paid and adjustment >= 0, "cash or price adjustment")
    row = dict(period=period, strategy=name, micro=fee, sales=len(records), cash=cash, no_best=cash - best,
               no_asset=cash - by_asset[top], drawdown=high_loss, positive=sum(t.net > 0 for t in records),
               stops=sum(t.reason == "stop" for t in records), passive=hold, usual=None, missing=labels["missing"],
               unresolved=labels["unresolved"], principal=principal, paid=paid, received=received,
               commission=commission, fixed=fixed, fees=commission + fixed, adverse_ticks=adjustment,
               expenses=commission + fixed + adjustment, best_sale=best, best_asset=top, asset_net=by_asset[top],
               peak=peak, reviews=(end - start) // 6)
    for field in ("busy", "late", "no_rank", "exhausted", "weekly_fail", "close_fail", "open_fail",
                  "selected", "rerouted", "alternate_sales", "repeat_sales", "up_sales", "down_sales"):
        row[field] = labels[field]
    for stage in ("rotate_skip", "size_skip"):
        row[stage] = sum(reasons[stage, s] for s in c.TICKERS)
    for s in c.TICKERS:
        row[s + "_sales"] = counts[s]
        row[s + "_net"] = by_asset[s]
    return row


def references():
    result = {}
    for source in ("transfer/Accounts.csv", "Accounts.csv"):
        with (PRIOR / source).open(encoding="utf-8", newline="") as stream:
            for r in csv.DictReader(stream):
                if r["rule"] != "robustness/omit_jump":
                    continue
                if source.startswith("transfer"):
                    if r["period"] != "early":
                        continue
                    period = "early"
                else:
                    period = {"all": "later", "recent": "recent"}[r["span"]]
                result[period, int(r["micro"])] = r
    require(len(result) == 12, "incomplete reference set")
    return result


def check_usual(row, reference):
    mapping = {key: key for key in ("sales", "cash", "no_best", "no_asset", "drawdown", "positive",
                                    "stops", "passive", "best_sale", "asset_net", "unresolved")}
    mapping["missing"] = "missing_entry"
    for s in c.TICKERS:
        for suffix in ("_net", "_sales"):
            mapping[s + suffix] = s + suffix
    if row["period"] == "early":
        mapping.update(fees="fees", fixed="fixed", adverse_ticks="adverse_ticks")
    else:
        mapping["peak"] = "peak"
    for k, old in mapping.items():
        require(row[k] == D(reference[old]), f"control mismatch {row['period']} {row['micro']} {k}")
    require(row["best_asset"] == reference["best_asset"], "control winner mismatch")
    return len(mapping) + 1


def compare(row, records, baseline, controls):
    row["usual"] = baseline["cash"]
    row["delta_cash"] = row["cash"] - baseline["cash"]
    row["delta_sales"] = row["sales"] - baseline["sales"]
    row["delta_expenses"] = row["expenses"] - baseline["expenses"]
    old = {(t.decision, t.symbol): t for t in controls}
    new = {(t.decision, t.symbol): t for t in records}
    lost, found, common = old.keys() - new.keys(), new.keys() - old.keys(), old.keys() & new.keys()
    row["same_entry"] = len(common)
    row["changed_units"] = sum(old[k].units != new[k].units for k in common)
    row["foregone"] = len(lost)
    row["new_entries"] = len(found)
    row["different_asset_same_hour"] = len({k[0] for k in lost} & {k[0] for k in found})
    row["foregone_net"] = sum(old[k].net for k in lost)
    row["new_net"] = sum(new[k].net for k in found)
    row["matched_delta"] = sum(new[k].net - old[k].net for k in common)
    require(row["delta_cash"] == row["new_net"] - row["foregone_net"] + row["matched_delta"], "net attribution")
    tests = {"cash": row["cash"] > 8, "passive": row["cash"] > row["passive"],
             "resolved": not (row["missing"] or row["unresolved"])}
    if row["period"] != "recent":
        tests.update(sales=row["sales"] >= 100, no_best=row["no_best"] > 8, no_asset=row["no_asset"] > 8)
        if row["strategy"] != "usual":
            tests["usual"] = row["cash"] > row["usual"]
    row["required"] = int(row["micro"] in (0, 200))
    row["failed_checks"] = "|".join(key for key, ok in tests.items() if not ok)


def sale_row(period, name, fee, t):
    return dict(period=period, strategy=name, micro=fee, decision=stamp(period, t.decision), symbol=t.symbol,
                entry=stamp(period, t.entry), exit=stamp(period, t.exit), reason=t.reason,
                units=t.units, buy=t.buy, sell=t.sale, debit=t.debit, credit=t.credit, net=t.net, settled=t.settled)


def main():
    require(sys.version_info[:2] == (3, 12), "use Python 3.12")
    rules, tapes = get_inputs()
    schedules = {p: build(tapes[p], start, end) for p, (start, end) in PERIODS.items()}
    prior = references()
    passive_cash = {(p, f): passive(p, tapes[p], rules, D(f) / 1000000) for p in PERIODS for f in FEES}
    rows, reasons_by_asset, ledgers = [], [], {}
    control_count = control_fields = 0
    for strategy in VARIANTS:
        if strategy != "usual":
            require(control_count == 12, "all controls must match before new comparisons")
        for period, (_, end) in PERIODS.items():
            for fee in FEES:
                records, labels, reasons = chronological(schedules[period], end, strategy,
                                                          D(fee) / 1000000, rules, tapes[period])
                row = summarize(period, strategy, fee, passive_cash[period, fee], records, labels, reasons,
                                tapes[period])
                ledgers[period, strategy, fee] = (row, records)
                if strategy == "usual":
                    control_fields += check_usual(row, prior[period, fee])
                    control_count += 1
                compare(row, records, *ledgers[period, "usual", fee])
                rows.append(row)
                for (stage, symbol), count in sorted(reasons.items()):
                    reasons_by_asset.append(dict(period=period, strategy=strategy, micro=fee,
                                                 stage=stage, symbol=symbol, count=count))
        if strategy == "usual":
            print(f"Verified {control_count} controls on {control_fields} fields before new comparisons", flush=True)
    require(len(ledgers) == 48 and len(rows) == 48, "incorrect comparison size")
    passes = {s: all(not r["failed_checks"] for r in rows if r["strategy"] == s and r["required"])
              for s in VARIANTS[1:]}
    for row in rows:
        row["strategy_pass"] = int(passes[row["strategy"]]) if row["strategy"] != "usual" else ""
    c.export(HERE / "Accounts.csv", rows)
    c.export(HERE / "Skipped.csv", reasons_by_asset)
    sale_rows = [sale_row(p, n, f, t) for (p, n, f), (_, tx) in ledgers.items() for t in tx]
    c.export(HERE / "Sales.csv", sale_rows)
    receipt = dict(accounts=len(rows), sales=len(sale_rows), controls=control_count, control_fields=control_fields,
                   reviews_per_calendar={p: len(v) for p, v in schedules.items()},
                   unresolved=sum(r["unresolved"] for r in rows), missing=sum(r["missing"] for r in rows),
                   passes=passes, replay_sha256=digest(Path(__file__)),
                   inputs={p.relative_to(P50).as_posix(): sha for p, sha in PINS.items()},
                   archived_source_sha256=c.PINS["Source.json"], archived_rules_sha256=c.PINS["Rules.json"],
                   outputs={name: {"sha256": digest(HERE / name), "bytes": (HERE / name).stat().st_size}
                            for name in ("Accounts.csv", "Sales.csv", "Skipped.csv")})
    (HERE / "Receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
