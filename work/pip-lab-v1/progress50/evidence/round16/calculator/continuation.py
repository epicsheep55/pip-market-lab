"""Evaluate one frozen exit policy independently. There is no new selector."""
import csv
import json
import sys
from collections import Counter, defaultdict
from decimal import Decimal as D
from pathlib import Path
from typing import NamedTuple

from extend import HERE, c, follow, get_bar, quote
from calculate import digest, require

BASE = HERE.parents[2]
EVIDENCE = HERE.parents[1]
OLD = EVIDENCE / "round7/calculator"
R5 = EVIDENCE / "round5/calculator"
R10 = EVIDENCE / "round10/calculator"
sys.path.insert(0, str(R5))
import replay as r

PINS = {
    BASE / "continuation/Plan.md": "b8eb685653aa86ac6fb14bdd700f8ba411c6be65bffb30272cc24be207a69afa",
    BASE / "support/Agreement.json": "07fc271a7cb69cca139d0708e3142a7118cb29b339383243c449adc6fd9f48d5",
    BASE / "support/Choices.csv": "2bbc9608099430656d5bf3ea01899ed7f33a27c0678bce7e9e42f0d52b4a4200",
    OLD / "Choices.csv": "2bbc9608099430656d5bf3ea01899ed7f33a27c0678bce7e9e42f0d52b4a4200",
    OLD / "Accounts.csv": "a9fcbe58488217157624d3057717534b9ae455defd27beb7358318ca3badcf4c",
    OLD / "Sales.csv": "ef86d0ac39c5fa4a1c58319a71e71eed22a3c998077926cf3c309c9ec3151735",
    R5 / "replay.py": "0ba543957918903dc316937c9ed66da9c8c4888a21cd5322abf40ecf7b07f063",
    R5 / "Sales.csv": "821cc2fca4fd0c375f62f3a69b01c954b66dc04860123d913a98a11243e60849",
    R10 / "Sales.csv": "73ef7e5e7ddab8166e5e4301e157246ff181a66a80d1d53674866d058cf28581",
    BASE / "timing/Prices.json": "c7bb221b9f273045af10e80654c02bae413130187c28099f65f1e9a46ac3ac09",
    BASE / "timing/Opportunities.csv": "08a4f1993ead3b8ef884fb821a061ad7004e2c7fb96d2814a102c996a65b8334",
}
FEES = (0, 200, 310, 3100)
INITIAL = D(8)
CAP = D(".62")


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream, strict=True)


def venue(period):
    return "early" if period == "early" else "later"


class Day(NamedTuple):
    entry: str
    exit: str
    reason: str
    units: D
    buy: D
    sell: D
    debit: D
    credit: D
    net: D


def first_day(t):
    return Day(t["entry"], t["exit"], t["reason"],
               *[D(t[k]) for k in ("units", "buy", "sell", "debit", "credit", "net")])


def stored(cache, key, source, record):
    if key in cache:
        require(cache[key][1] == record, "conflicting first-day records " + str(key))
    else:
        cache[key] = source, record


def locked():
    for path, pin in PINS.items():
        require(digest(path) == pin, "changed input " + path.name)
    alignment = json.loads((BASE / "support/Agreement.json").read_bytes())
    require(alignment["aligned"] and alignment["external"] == [PINS[OLD / "Accounts.csv"], PINS[OLD / "Sales.csv"]],
            "unverified old controls")
    require(json.loads((BASE / "timing/Prices.json").read_bytes())["ledger"] ==
            PINS[BASE / "timing/Opportunities.csv"], "changed first-day book")
    decisions = {}
    for row in read(BASE / "support/Choices.csv"):
        t, pick = row["decision_utc"], row["plurality"]
        require(t not in decisions and (not pick or pick in c.TICKERS), "invalid nomination")
        decisions[t] = pick
    expected = [r.stamp(p, h) for p in ("early", "later") for h in range(*r.PERIODS[p], 6)]
    require(list(decisions) == expected and len(decisions) == 3584, "incomplete decision clock")
    base = {(t["period"], int(t["micro"])): t for t in read(OLD / "Accounts.csv") if t["strategy"] == "plurality"}
    cache, controls = {}, defaultdict(dict)
    for x in read(BASE / "timing/Opportunities.csv"):
        key = x["venue"], int(x["micro"]), x["decision"], x["symbol"]
        require(x["status"] in ("ok", "close", "open") and key not in cache, "invalid opportunity")
        stored(cache, key, "timing", first_day(x) if x["status"] == "ok" else x["status"])
    require(len(cache) == 16986, "partial opportunity file")
    prior = defaultdict(lambda: INITIAL)
    for archive, column, label in ((OLD, "strategy", "round7"), (R5, "strategy", "round5"), (R10, "omitted", "round10")):
        for t in read(archive / "Sales.csv"):
            p, f, d, sym = t["period"], int(t["micro"]), t["decision"], t["symbol"]
            account = label, p, f, t[column]
            trade = first_day(t)
            require(trade.credit - trade.debit == trade.net and prior[account] + trade.net == D(t["settled"]),
                    "prior chronology")
            if prior[account] / 10 >= CAP:
                stored(cache, (venue(p), f, d, sym), label, trade)
            if archive == OLD and t[column] == "plurality":
                require(decisions[d] == sym and (d, sym) not in controls[p, f], "control purchase mismatch")
                controls[p, f][d, sym] = trade
            prior[account] = D(t["settled"])
    require(len(base) == len(controls) == 12, "missing control")
    for k, account in base.items():
        require(len(controls[k]) == int(account["sales"]) and
                INITIAL + sum(t.net for t in controls[k].values()) == D(account["cash"]), "control total")
    return decisions, base, controls, cache


def alternative(p, f, d, symbol, entry, tape, rule, order, fixed, actual, cache, cap):
    """After buying, find the day-one result. A cached result never decides whether to enter."""
    units, buy, debit = order
    key = venue(p), f, d, symbol
    horizon = entry + 24
    continued = any(a["extended"] for a in actual["attempts"])
    if cap == CAP and key in cache:
        source, ref = cache[key]
        require(isinstance(ref, Day), "cached rejection diverges")
        require((ref.units, ref.buy, ref.debit, ref.entry) == (units, buy, debit, r.stamp(p, entry)),
                "first-day size diverges")
        if continued:
            require(ref.reason == "time" and ref.exit == r.stamp(p, horizon), "missed first-day stop")
        else:
            require((r.stamp(p, actual["exit"]), actual["reason"], actual["sell"], actual["credit"]) ==
                    (ref.exit, ref.reason, ref.sell, ref.credit), "identical day divergence")
        return source, ref
    if not continued:
        source, elapsed, why = "same_sale", actual["exit"], actual["reason"]
        sell, credit = actual["sell"], actual["credit"]
    else:
        source, elapsed, why = "new_day_open", horizon, "time"
        bar = get_bar(tape, horizon)
        fill = quote(rule, units, bar.opening, fixed) if bar is not None else None
        if fill is None:
            return "unresolved", None
        sell, credit = fill
    record = Day(r.stamp(p, entry), r.stamp(p, elapsed), why, units, buy, sell, debit, credit, credit-debit)
    if cap == CAP:
        stored(cache, key, "this_study", record)
    return source, record


def play(p, micro, picks, rules, tapes, cache):
    start, end = r.PERIODS[p]
    fixed = D(micro) / 1000000
    wallet = INITIAL
    busy_through = -1
    sales, reviews, renewals = [], [], []
    unresolved = None
    tick_counts = Counter()
    for h in range(start, end, 6):
        d = r.stamp(p, h)
        s = picks[d]
        review = dict(period=p, micro=micro, decision=d, symbol=s, status="", available="", cap="",
                      units="", debit="")
        reviews.append(review)
        if unresolved is not None:
            review["status"] = "blocked"
            continue
        if not s:
            review["status"] = "blank"
            continue
        if h <= busy_through:
            review["status"] = "busy"
            continue
        if h + 25 >= end:
            review["status"] = "late"
            continue
        cap = min(wallet / 10, CAP)
        review.update(available=wallet, cap=cap)
        tape, spec = tapes[s], rules[s]
        entry = h + 1
        for when, stage in ((h-1, "close"), (entry, "open")):
            bar = get_bar(tape, when)
            if bar is None:
                review["status"] = "missing_entry"
                unresolved = dict(stage=stage, decision=d, symbol=s, hour=r.stamp(p, when), debit=D(0))
                break
            order = c.size(spec, bar.close if stage == "close" else bar.opening, wallet, fixed)
            if order is None:
                review["status"] = stage
                key = venue(p), micro, d, s
                if cap == CAP and key in cache:
                    require(cache[key][1] == stage, "cached refusal diverges")
                break
        if review["status"]:
            continue
        units, buy, debit = order
        review.update(units=units, debit=debit)
        actual = follow(tape, spec, entry, end, units, buy, debit, fixed)
        for i, attempt in enumerate(actual["attempts"], 1):
            renewals.append(dict(period=p, micro=micro, decision=d, symbol=s, day=i,
                                 scheduled=r.stamp(p, attempt["scheduled"]),
                                 decision_at=r.stamp(p, attempt["scheduled"] - 1),
                                 quote_hour=r.stamp(p, attempt["quote_hour"]), units=units, debit=debit,
                                 estimate=attempt["estimate"], hurdle=attempt["hurdle"],
                                 room=int(attempt["room"]), approved=int(attempt["approved"]),
                                 extended=int(attempt["extended"]), overridden=int(attempt["overridden"])))
        if actual["exit"] is None:
            review["status"] = "unresolved"
            unresolved = dict(stage="sale_or_estimate", decision=d, symbol=s, hour=r.stamp(p, actual["missing"]),
                              debit=debit)
            continue
        source, day = alternative(p, micro, d, s, entry, tape, spec, order, fixed, actual, cache, cap)
        if day is None:
            review["status"] = "unresolved"
            unresolved = dict(stage="first_day", decision=d, symbol=s, hour=r.stamp(p, entry + 24), debit=debit)
            continue
        tick_counts[source] += 1
        busy_through = actual["exit"]
        credit = actual["credit"]
        net = credit - debit
        wallet += net
        extended = sum(a["extended"] for a in actual["attempts"])
        fees = units * (buy + actual["sell"]) * D(".001") + fixed * 2
        require(net == units * (actual["sell"] - buy) - fees, "position fee reconciliation")
        review["status"] = "bought"
        sales.append(dict(period=p, micro=micro, decision=d, symbol=s, entry=r.stamp(p, entry),
                          exit=r.stamp(p, busy_through), reason=actual["reason"], units=units, buy=buy,
                          sell=actual["sell"], debit=debit, credit=credit, net=net, settled=wallet,
                          day_exit=day.exit, day_reason=day.reason, day_sell=day.sell, day_credit=day.credit,
                          day_net=day.net, extended=extended, attempts=len(actual["attempts"]), cap=cap,
                          hold_delta=credit-day.credit, duration=busy_through-entry, fees=fees, day_source=source))
    return sales, reviews, renewals, unresolved, tick_counts


def summarize(p, fee, baseline, prior, trades, reviews, attempts, unresolved):
    start, end = r.PERIODS[p]
    counts = Counter(x["status"] for x in reviews)
    require(len(reviews) == (end - start) // 6 and counts["bought"] == len(trades), "review count")
    balance = peak = INITIAL
    drawdown = best = D(0)
    gains, visits = Counter(), Counter()
    new = {}
    for t in trades:
        balance += t["net"]
        require(balance == t["settled"], "settled cash")
        peak = max(peak, balance)
        drawdown = max(drawdown, peak-balance)
        best = max(best, t["net"])
        gains[t["symbol"]] += t["net"]
        visits[t["symbol"]] += 1
        new[t["decision"], t["symbol"]] = t
    winner = max((s for s in sorted(gains) if gains[s] > 0), key=gains.get, default="")
    added, displaced, common = new.keys()-prior.keys(), prior.keys()-new.keys(), new.keys() & prior.keys()
    hold_delta = sum(t["net"] - t["day_net"] for t in trades)
    added_net = sum(new[k]["day_net"] for k in added)
    displaced_net = sum(prior[k].net for k in displaced)
    size_delta = sum(new[k]["day_net"] - prior[k].net for k in common)
    changed = sum(new[k]["units"] != prior[k].units for k in common)
    for k in common:
        if new[k]["units"] == prior[k].units:
            require(new[k]["day_net"] == prior[k].net, "same-lot day discrepancy")
    control = D(baseline["cash"])
    sol = D(baseline["passive"])
    complete = unresolved is None
    if complete:
        require(balance - control == hold_delta + added_net - displaced_net + size_delta, "bridge mismatch")
        require(sum(t["extended"] for t in trades) == sum(t["extended"] for t in attempts), "renewal counts")
    row = dict(period=p, micro=fee, sales=len(trades), cash=balance if complete else None,
               no_best=balance-best if complete else None, no_asset=balance-gains[winner] if complete else None,
               drawdown=drawdown, positive=sum(t["net"] > 0 for t in trades), stops=sum(t["reason"] == "stop" for t in trades),
               passive=sol, usual=control, control=control, control_sales=len(prior), missing=counts["missing_entry"],
               unresolved=counts["unresolved"], outstanding_debit=unresolved["debit"] if unresolved else 0,
               attempts=len(attempts), approved=sum(t["approved"] for t in attempts),
               extensions=sum(t["extended"] for t in attempts), overridden=sum(t["overridden"] for t in attempts),
               extended_sales=sum(t["extended"] > 0 for t in trades),
               max_extensions=max((t["extended"] for t in trades), default=0),
               total_fees=sum(t["fees"] for t in trades), paid=sum(t["debit"] for t in trades),
               received=sum(t["credit"] for t in trades), best_sale=best, best_asset=winner, asset_net=gains[winner],
               reviews=len(reviews), blank=counts["blank"], busy=counts["busy"], late=counts["late"],
               failed_close=counts["close"], failed_open=counts["open"], blocked=counts["blocked"],
               common=len(common), changed_units=changed, added=len(added), displaced=len(displaced),
               hold_delta=hold_delta if complete else None, added_net=added_net if complete else None,
               displaced_net=displaced_net if complete else None, size_delta=size_delta if complete else None,
               delta=balance-control if complete else None, primary=int(fee in (0, 200)))
    for s in c.TICKERS:
        row[s + "_sales"], row[s + "_net"] = visits[s], gains[s]
    tests = {"cash": balance > 8, "control": balance > control, "passive": balance > sol}
    if p != "recent":
        tests.update(sales=len(trades) >= 100, no_best=balance-best > 8, no_asset=balance-gains[winner] > 8)
    row["failed_checks"] = "|".join(k for k, passed in tests.items() if not passed) if complete else "unresolved"
    return row


def main():
    require(sys.version_info[:2] == (3, 12), "use Python 3.12")
    initial_hashes = {name: digest(HERE / name) for name in ("extend.py", "continuation.py")}
    picks, baseline, prior, cache = locked()
    cache_count = len(cache)
    rules, tapes = r.get_inputs()
    all_sales, all_reviews, all_attempts, summary, blocked = [], [], [], [], []
    sources = Counter()
    for p in r.PERIODS:
        for f in FEES:
            sales, reviews, attempts, unresolved, usage = play(p, f, picks, rules, tapes[p], cache)
            sources.update(usage)
            all_sales += sales
            all_reviews += reviews
            all_attempts += attempts
            if unresolved:
                blocked.append(dict(period=p, micro=f, **unresolved))
            summary.append(summarize(p, f, baseline[p, f], prior[p, f], sales, reviews, attempts, unresolved))
    require(len(summary) == 12 and sum(sources.values()) == len(all_sales), "case count")
    require(all(digest(HERE / name) == pin for name, pin in initial_hashes.items()), "method changed")
    tables = {"Accounts.csv": summary, "Sales.csv": all_sales, "Reviews.csv": all_reviews, "Renewals.csv": all_attempts}
    for file, rows in tables.items():
        c.export(HERE / file, rows)
    receipt = dict(verified_control_histories=len(prior), verified_decisions=len(picks),
                   candidate_accounts=len(summary), archived_first_days=cache_count,
                   source_counts=dict(sources), sales=len(all_sales), reviews=len(all_reviews),
                   estimates=len(all_attempts), extensions=sum(t["extended"] for t in all_attempts),
                   unavailable=blocked, cleared=all(not row["failed_checks"] for row in summary if row["primary"]),
                   inputs={p.relative_to(BASE).as_posix(): sha for p, sha in PINS.items()},
                   archive_helpers={p.relative_to(c.LAB).as_posix(): sha for p, sha in r.PINS.items()
                                    if p.name in ("calculate.py", "verify.py")},
                   source=c.PINS["Source.json"], rules=c.PINS["Rules.json"], code=initial_hashes,
                   outputs={file: digest(HERE / file) for file in tables})
    (HERE / "Receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
