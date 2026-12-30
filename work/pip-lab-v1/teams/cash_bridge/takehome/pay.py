"""PIP-281. Vary take-home wages during spending separately from annual savings."""
from collections import defaultdict
import csv
import datetime
from decimal import Decimal as D, getcontext
import hashlib
import io
import itertools
import json
from math import fsum
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
MAIN = HERE.parent
sys.path.insert(0, str(MAIN))
import bridge as main

getcontext().prec = 34
check = main.check
sha = main.sha
PIN = HERE / "Seal.json"
KEY = ("strategy", "cost", "contribution", "pay", "shock", "omit")


def write(name, data):
    if isinstance(data, list):
        out = io.StringIO()
        dest = csv.DictWriter(out, fieldnames=data[0], lineterminator="\n")
        dest.writeheader()
        dest.writerows(data)
        buf = out.getvalue().encode("ascii")
    else:
        buf = main.payload(data)
    path = HERE / name
    check(path == path.resolve() and path.parent == HERE, "target")
    if not path.exists():
        with path.open("xb") as f:
            f.write(buf)
    check(sha(path) == hashlib.sha256(buf).hexdigest(), "changed output " + name)
    return sha(path)


def inputs():
    fixed = {
        HERE / "Plan.md": "e0018b1e0c38371e8139f53ed30a7172b2cf98ced5ca766eb6f4f506c21d1cc9",
        MAIN / "Seal.json": "29b2dd80d0294f73e0ae20957ddcdc44f8c732ce41381215170eb415dcff2a2d",
        MAIN / "Summary.json": "1ec48422e7c7d0d7b3c87081b8e3745119604f1f644e76fec373ca9544ae67b4",
        HERE / "pay.py": sha(HERE / "pay.py"),
    }
    for file, digest in main.readjson(MAIN / "Summary.json")["files"].items():
        fixed[MAIN / file] = digest
    for file, digest in fixed.items():
        check(sha(file) == digest, "input " + str(file))
    check(main.readjson(MAIN / "Seal.json")["inputs"] == main.guard(), "main receipt")
    return {p.relative_to(MAIN).as_posix(): v for p, v in fixed.items()}


def relevant(name):
    with (MAIN / name).open(newline="", encoding="ascii") as f:
        for r in csv.DictReader(f):
            if (r["start"] == "2017-01" and r["policy"] == "bridge" and r["contribution"] != "0" and
                    r["shock"] in ("steady", "consecutive")):
                yield (r["strategy"], r["cost"], int(r["contribution"]), r["shock"], r["omit"]), r


def audit(opening, weights, begin, end, rate):
    # All holdings were closed last month. Recreate net proceeds in dollars via price ratios.
    demands = {s: opening * D(str(w)) for s, w in weights.items()}
    active = {s: w for s, w in demands.items() if w >= 25}
    count = len(active)
    if count == 0:
        return opening, D(0), count
    budget = (opening - count) / (1 + rate)
    bought = min(budget, sum(active.values()))
    check(bought > 0, "no budget")
    sold = bought * sum(w * D(str(end[s])) / D(str(begin[s])) for s, w in active.items()) / sum(active.values())
    charges = 2 * count + rate * (bought + sold)
    return opening + sold - bought - charges, charges, count


def price(case, pay, ref, ledger, market, checks):
    method, cost, saved, shock, omit = case
    key = dict(zip(KEY, (method, cost, saved, pay, shock, omit), strict=True))
    engine, sessions, weights = market
    book = engine.Balance(cost, "retain")
    rate = D("0.0005") if cost == "standard" else D("0.002")
    supplied = 40000 + 60 * saved
    switch = float(ref["switch_wealth"])
    book.cash = float(ref["switch_portfolio"])
    carry = round(100 * float(ref["switch_cash"]))
    pending = 0
    rows = []
    def match(x, y, context):
        err = abs(float(x) - float(y))
        check(err < main.TOL, (key, context, x, y))
        checks[context][0] += 1
        checks[context][1] = max(checks[context][1], err)
    check(len(ledger) == 54 and not float(ledger[0]["released"]), "opening reserve")
    for n, orig in enumerate(ledger, 61):
        opening = book.cash
        month = orig["month"]
        clock = sessions[month]
        check(n == int(orig["n"]) and len(clock) > 15, "market session")
        paid_work = 0 if shock == "consecutive" and n in (61, 62) else pay
        released = pending
        carry += released + paid_work * 100
        paid = min(400000, carry)
        carry -= paid
        book.tally()
        if n == 61:
            match(opening, orig["opening"], "prefix")
            book.cash = opening + float(orig["gain"])
            match(book.cash, float(orig["closing"]) + float(orig["allocated"]), "prefix")
            book.fees = float(orig["fees"])
            book.delay = int(orig["invested_days"]) > 0
        else:
            target = weights[method, month]
            if omit != "none" and ref["omit_from"] <= month <= ref["omit_to"]:
                target = {}
            start = clock[3 if book.delay else 0][1]
            end = clock[-1][1]
            book.buy(start, target)
            book.delay = bool(book.sell(end, {}))
            analytic, charges, count = audit(previous, target, start, end, rate)
            check(not book.positions and count == book.buys == book.sales, "full exits")
            match(analytic, book.cash, "repricing")
            match(charges, book.fees, "repricing")
        gain = book.cash - opening
        pending = min(400000 - carry, main.surplus(book.cash, supplied))
        check(pending >= 0, "negative allocation")
        previous = D(str(book.cash)) - D(pending) / 100 if n == 61 else analytic - D(pending) / 100
        book.cash -= pending / 100
        check(not pending or book.cash >= supplied - main.TOL, "principal")
        assets = book.cash + (pending + carry) / 100
        row = dict(**key, n=n, month=month, opening=opening, closing=book.cash, gain=gain,
                   income=paid_work, paid=paid / 100, gap=4000 - paid / 100, carry=carry / 100,
                   pending=pending / 100, released=released / 100, fees=book.fees, assets=assets)
        rows.append(row)
        if pay == saved:
            for col in ("opening", "closing", "gain", "income", "paid", "gap", "carry", "pending", "released", "fees"):
                match(row[col], orig[col], "matched")
    def total(field):
        return fsum(r[field] for r in rows)
    match(40000 + 60 * saved + total("income") + float(ref["saving_gain"]) + total("gain"),
          total("paid") + assets, "wealth")
    match(total("paid") + total("gap"), 216000, "wealth")
    short = [r for r in rows if r["gap"] > 0]
    all_goals = (not short and assets >= switch - main.TOL and pending + carry == 400000
                 and book.cash >= supplied - main.TOL)
    if method == "cash":
        check(total("gain") == total("fees") == total("pending") == 0, "cash")
    result = dict(**key, supplied=supplied, income=total("income"), switch_wealth=switch,
                  gain=total("gain"), fees=total("fees"), paid=total("paid"),
                  full=54 - len(short), gap=total("gap"), first_miss=short[0]["month"] if short else None,
                  final_cash=book.cash, carry=carry / 100, pending=pending / 100, assets=assets,
                  wealth_change=assets - switch, principal_short=max(0, supplied - book.cash),
                  bills_ok=not short, all_goals=all_goals)
    if pay == saved:
        for field in ("paid", "full", "gap", "final_cash", "carry", "pending", "wealth_change"):
            match(result[field], ref[field], "matched")
    return result, rows


def summarize(data):
    out = []
    for method, saved in itertools.product(main.METHODS, (1000, 2000)):
        path = [r for r in data if r["strategy"] == method and r["contribution"] == saved]
        for cost in ("standard", "stress", "both"):
            for group in ("base", "all"):
                sample = [r for r in path if (cost == "both" or r["cost"] == cost) and
                          (group == "all" or (r["shock"] == "steady" and r["omit"] == "none"))]
                row = dict(strategy=method, contribution=saved, cost=cost, group=group,
                           conditions_per_amount=len(sample) // 21)
                for criterion in ("bills_ok", "all_goals"):
                    passed = [p for p in range(0, 2001, 100) if all(r[criterion] for r in sample if r["pay"] == p)]
                    row[criterion + "_first"] = passed[0] if passed else None
                    row[criterion + "_amounts"] = " ".join(map(str, passed))
                out.append(row)
    return out


def run():
    check(main.readjson(PIN)["inputs"] == inputs(), "seal")
    engine, sessions, weights, _ = main.prior().market()
    for ym in sessions:
        weights["blend_no_spy", ym] = {s: w for s, w in weights["blend", ym].items() if s != "SPY"}
    controls = dict(relevant("Accounts.csv"))
    logs = defaultdict(list)
    for key, row in relevant("Months.csv"):
        if int(row["n"]) > 60:
            logs[key].append(row)
    check(len(controls) == len(logs) == 120, "controls")
    stats = defaultdict(lambda: [0, 0.])
    results, endpoints = [], []
    for case, ref in controls.items():
        for p in range(0, 2001, 100):
            result, ledger = price(case, p, ref, logs[case], (engine, sessions, weights), stats)
            results.append(result)
            if p in (1000, 2000):
                endpoints.extend(ledger)
    crossing = summarize(results)
    check(len(results) == 2520 and len(endpoints) == 12960 and len(crossing) == 72, "grid")
    files = {name: write(name, rows) for name, rows in
             (("Accounts.csv", results), ("Months.csv", endpoints), ("Thresholds.csv", crossing))}
    print(write("Summary.json", dict(task="PIP-281", seal=sha(PIN), files=files, checks=stats,
                                    accounts=len(results), retained_months=len(endpoints), matched_paths=len(controls),
                                    unseen_observations=0, unavailable_prices=0, actual_orders=0,
                                    thresholds=crossing)))


if __name__ == "__main__":
    check(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "Python 3.12 -B")
    if sys.argv[1:] == ["seal"]:
        check(not PIN.exists(), "sealed")
        print(write("Seal.json", dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(), inputs=inputs())))
    else:
        check(not sys.argv[1:], "unknown option")
        run()
