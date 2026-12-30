"""Continuation on previously signed availability schedules. No choice generation."""
import json
import sys
from collections import Counter, defaultdict
from decimal import Decimal as D
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[2]
DAILY = HERE.parents[1] / "round10/calculator"
EXIT = HERE.parents[1] / "round16/calculator"
sys.path.insert(0, str(EXIT))
from continuation import c, r, follow, get_bar, digest, require, read

PERIODS = ("early", "later")
FEES = (0, 200)
OMITTED = (*c.TICKERS, "TAO+ZEC")
PINS = {
    BASE / "continuation/Missing.md": "8fa36790191e05ea0088f06b266dda7048c29ed1330cab5a44b780a0d79eb8ba",
    BASE / "support/Availability-choices.csv": "c203f6d01a71a680ffebd11452f669827948ea3b7f511cb202cc04b47134e360",
    DAILY / "Receipt.json": "7813dc2c0255e6d570c96405925bbbfaa460e9b35be053cdca871213b14930fc",
    DAILY / "Frozen.json": "c173d727ff78d7e8d26b865fe63e6417e3805a64c263be08ee12ea3dc4b609b4",
    EXIT / "Receipt.json": "03b91f21d3afca1ad219c10a4694acadebd8c48440217fef98ce46439a6d5a4e",
    EXIT / "extend.py": "699ad3891d3aa1db85682debd94c080f7be0bb9a29d0a5f514b942529b2bee22",
    EXIT / "continuation.py": "43c1232cc8b48a54f68ec0213a545035705dfcfa1cddae7b0cb6d4ca23978b8b",
}


def schedules():
    for path, pin in PINS.items():
        require(digest(path) == pin, "changed input " + path.name)
    for folder, name, outputs in ((DAILY, "Receipt.json", ("Accounts.csv", "Sales.csv")),
                                  (DAILY, "Frozen.json", ("Choices.csv",)),
                                  (EXIT, "Receipt.json", ("Reviews.csv", "Sales.csv", "Accounts.csv"))):
        hashes = json.loads((folder / name).read_bytes())["outputs"]
        require(all(digest(folder / f) == hashes[f] for f in outputs), "changed archive")
    clock = {p: [r.stamp(p, d) for d in range(*r.PERIODS[p], 6)] for p in PERIODS}
    recorded = {(t["period"], t["omitted"], t["decision_utc"]): t["symbol"]
                for t in read(DAILY / "Choices.csv") if t["omitted"] != "full"}
    require(len(recorded) == 28672, "incomplete prior schedule")
    result = defaultdict(list)
    for t in read(BASE / "support/Availability-choices.csv"):
        p, name, d, sym = (t[k] for k in ("period", "omitted", "decision_utc", "symbol"))
        require(p in PERIODS and name in OMITTED and (not sym or sym in c.TICKERS), "invalid schedule")
        require(sym not in name.split("+") and recorded.pop((p, name, d)) == sym, "changed or excluded choice")
        series = result[p, name]
        require(clock[p][len(series)] == d, "calendar order")
        series.append(sym)
    require(not recorded and len(result) == 16, "incomplete schedule")
    return result


class Outcome(NamedTuple):
    exit: str
    reason: str
    sell: D
    credit: D
    extensions: int
    attempts: int
    duration: int


def entry_key(p, micro, d, sym, cap):
    # Each period fixes its venue. The explicit end is also part of the identity.
    return p, r.PERIODS[p][1], micro, d, sym, cap


def put(book, k, source, value):
    if k in book:
        require(book[k][1] == value, "reused object differs")
    else:
        book[k] = source, value


def history():
    daily = {(x["period"], x["omitted"], int(x["micro"])): x for x in read(DAILY / "Accounts.csv")}
    full = {(x["period"], int(x["micro"])): x for x in read(EXIT / "Accounts.csv")
            if x["period"] in PERIODS and int(x["micro"]) in FEES}
    require(len(daily) == 32 and len(full) == 4, "control count")
    entries, exits = {}, {}
    for x in read(EXIT / "Reviews.csv"):
        p, fee, stage = x["period"], int(x["micro"]), x["status"]
        if p in PERIODS and fee in FEES and stage in ("close", "open"):
            k = entry_key(p, fee, x["decision"], x["symbol"], D(x["cap"]))
            put(entries, k, "round16", stage)
    for x in read(EXIT / "Sales.csv"):
        p, fee = x["period"], int(x["micro"])
        if p not in PERIODS or fee not in FEES:
            continue
        key = entry_key(p, fee, x["decision"], x["symbol"], D(x["cap"]))
        order = tuple(D(x[f]) for f in ("units", "buy", "debit"))
        put(entries, key, "round16", order)
        put(exits, (key, order), "round16", Outcome(x["exit"], x["reason"], D(x["sell"]), D(x["credit"]),
                                                   int(x["extended"]), int(x["attempts"]), int(x["duration"])))
    for x in read(DAILY / "Sales.csv"):
        p, fee = x["period"], int(x["micro"])
        if p not in PERIODS or fee not in FEES:
            continue
        before = D(x["settled"]) - D(x["net"])
        cap = min(before / 10, D(".62"))
        key = entry_key(p, fee, x["decision"], x["symbol"], cap)
        order = tuple(D(x[f]) for f in ("units", "buy", "debit"))
        put(entries, key, "round10", order)
    return daily, full, entries, exits


def new_entry(tape, h, rule, balance, fixed):
    for i, stage in ((h - 1, "close"), (h + 1, "open")):
        bar = get_bar(tape, i)
        if bar is None:
            return "missing"
        order = c.size(rule, bar.close if stage == "close" else bar.opening, balance, fixed)
        if not order:
            return stage
    return order


def new_exit(tape, rule, p, h, order, fixed):
    end = r.PERIODS[p][1]
    sale = follow(tape, rule, h+1, end, *order, fixed)
    if sale["exit"] is None:
        return None
    return Outcome(r.stamp(p, sale["exit"]), sale["reason"], sale["sell"], sale["credit"],
                   sum(t["extended"] for t in sale["attempts"]), len(sale["attempts"]), sale["exit"]-h-1)


def calculate(p, omission, fee, seq, rules, tapes, stores, usage, failures):
    daily, full, entries, exits = stores
    start, end = r.PERIODS[p]
    fixed = D(fee) / 1000000
    balance = peak = D(8)
    best = drop = outstanding = D(0)
    stop_hour = -1
    sales, skipped, gains = [], Counter(), Counter()
    for h, s in zip(range(start, end, 6), seq, strict=True):
        if skipped["unresolved"] or skipped["missing"]:
            skipped["blocked"] += 1
            continue
        if not s:
            skipped["blank"] += 1
            continue
        if h <= stop_hour:
            skipped["busy"] += 1
            continue
        if h + 25 >= end:
            skipped["late"] += 1
            continue
        d = r.stamp(p, h)
        cap = min(balance / 10, D(".62"))
        k = entry_key(p, fee, d, s, cap)
        new = k not in entries
        if new:
            put(entries, k, "shared", new_entry(tapes[s], h, rules[s], balance, fixed))
        source, order = entries[k]
        usage["entry_new" if new else "entry_" + source] += 1
        if isinstance(order, str):
            skipped[order] += 1
            if order == "missing":
                failures.append(dict(period=p, omitted=omission, micro=fee, decision=d, symbol=s, debit="0", stage="entry"))
            continue
        units, buy, debit = order
        require(s not in omission.split("+") and debit == units * buy * D("1.001") + fixed and
                debit <= cap < debit + rules[s]["step"] * buy * D("1.001") and units * buy >= D(".42"),
                "invalid archived or new order")
        new = (k, order) not in exits
        if new:
            put(exits, (k, order), "shared", new_exit(tapes[s], rules[s], p, h, order, fixed))
        source, result = exits[k, order]
        origin = "new" if new else source
        usage["exit_" + origin] += 1
        if result is None:
            skipped["unresolved"] += 1
            outstanding = debit
            failures.append(dict(period=p, omitted=omission, micro=fee, decision=d, symbol=s,
                                 units=str(units), buy=str(buy), debit=str(debit), stage="sale"))
            continue
        stop_hour = h + 1 + result.duration
        require(stop_hour < end and r.stamp(p, stop_hour) == result.exit, "reused exit clock")
        net = result.credit - debit
        balance += net
        best = max(best, net)
        peak = max(peak, balance)
        drop = max(drop, peak - balance)
        gains[s] += net
        charges = (buy + result.sell) * units * D(".001") + 2 * fixed
        require(net == (result.sell - buy) * units - charges, "settlement mismatch")
        sales.append(dict(period=p, omitted=omission, micro=fee, decision=d, symbol=s,
                          entry=r.stamp(p, h+1), exit=result.exit, reason=result.reason, units=units, buy=buy,
                          sell=result.sell, debit=debit, credit=result.credit, net=net, settled=balance,
                          extended=result.extensions, attempts=result.attempts, cap=cap, duration=result.duration,
                          fees=charges, exit_source=origin))
    winner = max((s for s in sorted(gains) if gains[s] > 0), key=gains.get, default="")
    ready = not (skipped["unresolved"] or skipped["missing"])
    require(sum(skipped.values()) + len(sales) == len(seq), "unaccounted decision")
    prior = daily[p, omission, fee]
    complete = full[p, fee]
    require(D(prior["passive"]) == D(complete["passive"]), "passive reference mismatch")
    row = dict(period=p, omitted=omission, micro=fee, sales=len(sales), cash=balance if ready else None,
               no_best=balance-best if ready else None, no_asset=balance-gains[winner] if ready else None,
               drawdown=drop, positive=sum(t["net"] > 0 for t in sales), stops=sum(t["reason"] == "stop" for t in sales),
               missing=skipped["missing"], unresolved=skipped["unresolved"], outstanding_debit=outstanding,
               attempts=sum(t["attempts"] for t in sales), extensions=sum(t["extended"] for t in sales),
               extended_sales=sum(t["extended"] > 0 for t in sales), total_fees=sum(t["fees"] for t in sales),
               paid=sum(t["debit"] for t in sales), received=sum(t["credit"] for t in sales), best_sale=best,
               best_asset=winner, asset_net=gains[winner], peak=peak, reviews=len(seq), blank=skipped["blank"],
               busy=skipped["busy"], late=skipped["late"], failed_close=skipped["close"],
               failed_open=skipped["open"], blocked=skipped["blocked"], daily=prior["cash"], full=complete["cash"],
               passive=complete["passive"])
    return row, sales


def main():
    require(sys.version_info[:2] == (3, 12), "use Python 3.12")
    seq = schedules()
    prior = history()
    rules, data = r.get_inputs()
    rows, sales, failures, usage = [], [], [], Counter()
    for p in PERIODS:
        for name in OMITTED:
            for fee in FEES:
                row, ledger = calculate(p, name, fee, seq[p, name], rules, data[p], prior, usage, failures)
                rows.append(row)
                sales.extend(ledger)
    require(len(rows) == 32 and sum(x["reviews"] for x in rows) == 57344, "incomplete accounts")
    c.export(HERE / "Accounts.csv", rows)
    c.export(HERE / "Sales.csv", sales)
    receipt = dict(verified_decisions=sum(map(len, seq.values())), histories=len(rows), sales=len(sales),
                   missing=sum(x["missing"] for x in rows), unresolved=sum(x["unresolved"] for x in rows),
                   failures=failures, usage=dict(usage), source_sha256=digest(HERE / "reuse.py"),
                   inputs={p.relative_to(BASE).as_posix(): sha for p, sha in PINS.items()},
                   outputs={k: digest(HERE / k) for k in ("Accounts.csv", "Sales.csv")})
    (HERE / "Receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
