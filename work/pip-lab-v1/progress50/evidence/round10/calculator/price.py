"""Charge the frozen availability schedules under the earlier independent account model."""
import json
import sys
from collections import defaultdict
from decimal import Decimal as D

from derive import BASE, HERE, PREV, OMISSIONS, clock, digest, fingerprint, load_csv, require
from settle import c, r, hour

PINS = {
    HERE / "Frozen.json": "c173d727ff78d7e8d26b865fe63e6417e3805a64c263be08ee12ea3dc4b609b4",
    PREV / "Accounts.csv": "a9fcbe58488217157624d3057717534b9ae455defd27beb7358318ca3badcf4c",
    PREV / "Sales.csv": "ef86d0ac39c5fa4a1c58319a71e71eed22a3c998077926cf3c309c9ec3151735",
    PREV / "settle.py": "695ca844ef44bc0782c5ffc8855b555aa505e07b7783209a02aa7807b5d78442",
    HERE.parents[1] / "round5/calculator/replay.py": "0ba543957918903dc316937c9ed66da9c8c4888a21cd5322abf40ecf7b07f063",
}
PERIODS = ("early", "later")
FEES = (0, 200)


def schedules():
    for filename, pin in PINS.items():
        require(digest(filename) == pin, "changed control file")
    receipt = json.loads((HERE / "Frozen.json").read_bytes())
    require(digest(HERE / "derive.py") == receipt["derive_sha256"], "changed decision method")
    for path, pin in receipt["outputs"].items():
        require(digest(HERE / path) == pin, "changed schedule")
    for path, pin in receipt["inputs"].items():
        require(digest(BASE / path) == pin, "changed decision input")
    series = defaultdict(list)
    clocks = {p: clock(p) for p in PERIODS}
    for x in load_csv(HERE / "Choices.csv"):
        p, omitted = x["period"], x["omitted"]
        schedule = series[p, omitted]
        require(clocks[p][len(schedule)] == x["decision_utc"], "review out of order")
        schedule.append(x["symbol"])
    for row in load_csv(HERE / "Schedules.csv"):
        picks = series[row["period"], row["omitted"]]
        require(fingerprint(picks) == row["sha256"] and len(picks) == int(row["reviews"]), "digest mismatch")
    require(len(series) == 18, "missing schedules")
    return series


def archived(series):
    accounts, ledger = {}, defaultdict(list)
    for row in load_csv(PREV / "Accounts.csv"):
        period, fee, name = row["period"], int(row["micro"]), row["strategy"]
        if period in PERIODS and fee in FEES and name in ("weekly", "plurality"):
            accounts[period, fee, name] = row
    for t in load_csv(PREV / "Sales.csv"):
        p, f, n = t["period"], int(t["micro"]), t["strategy"]
        if (p, f, n) not in accounts:
            continue
        record = c.Sale(hour(p, t["decision"]), t["symbol"], hour(p, t["entry"]), hour(p, t["exit"]),
                        t["reason"], *[D(t[k]) for k in ("units", "buy", "sell", "debit", "credit", "net", "settled")])
        if n == "plurality":
            require(series[p, "full"][(record.decision - 168) // 6] == record.symbol, "prior trade mismatch")
        ledger[p, f, n].append(record)
    require(len(accounts) == len(ledger) == 8, "incomplete controls")
    result = []
    for p in PERIODS:
        for f in FEES:
            weekly, full = accounts[p, f, "weekly"], accounts[p, f, "plurality"]
            require(weekly["passive"] == full["passive"] and weekly["cash"] == full["usual"], "baseline mismatch")
            for n in ("weekly", "plurality"):
                ref = accounts[p, f, n]
                tx = ledger[p, f, n]
                require(int(ref["sales"]) == len(tx) and tx[-1].settled == D(ref["cash"]), "prior ledger mismatch")
            result.append(dict(period=p, micro=f, full_sales=full["sales"], full=full["cash"],
                               weekly=weekly["cash"], passive=weekly["passive"]))
    return accounts, ledger, result


def reviews(p, prices, picks):
    start, end = r.PERIODS[p]
    result = []
    for d, sym in zip(range(start, end, 6), picks, strict=True):
        # Breadth labels describe already chosen trades only. They never select or replace an asset.
        if sym:
            rising = sum(prices[s][d-1].close > prices[s][d-25].close for s in c.TICKERS)
            label = "up" if rising >= 5 else "down" if rising <= 2 else "flat"
            single = (r.Candidate(sym, prices[sym][d-1].close, True),)
        else:
            single, label = (), "flat"
        result.append((d, label, single))
    return result


def row_keys(row, omitted):
    return {("omitted" if k == "strategy" else k): (omitted if k == "strategy" else v) for k, v in row.items()}


def resolve(row):
    tests = (("cash", D(row["cash"]) > 8), ("passive", D(row["cash"]) > D(row["passive"])),
             ("sales", int(row["sales"]) >= 100), ("resolved", not (int(row["missing"]) + int(row["unresolved"]))))
    row["failed_checks"] = "|".join(name for name, ok in tests if not ok)
    row["strategy_pass"] = ""  # Only diagnostic counts were prespecified.


def tallies(rows):
    summary = []
    for p in PERIODS:
        for group, names in (("single", OMISSIONS[1:-1]), ("TAO+ZEC", OMISSIONS[-1:])):
            eligible = {n: [row for row in rows if row["period"] == p and row["omitted"] == n] for n in names}
            require(all(len(group_rows) == 2 for group_rows in eligible.values()), "missing pair")
            money = {n for n, accounts in eligible.items() if all(D(x["cash"]) > 8 for x in accounts)}
            both = {n for n in money if all(D(x["cash"]) > D(x["passive"]) for x in eligible[n])}
            enough = {n for n, accounts in eligible.items() if all(int(x["sales"]) >= 100 for x in accounts)}
            summary.append(dict(period=p, group=group, count=len(names), cash=len(money), cash_passive=len(both),
                                sales_100=len(enough), all_three=len(enough & both),
                                surviving="|".join(sorted(both & enough))))
    return summary


def main():
    require(sys.version_info[:2] == (3, 12), "use Python 3.12")
    seq = schedules()
    prior, history, controls = archived(seq)
    rules, tapes = r.get_inputs()
    accounts, sales, cache = [], [], {}
    computed = 0
    for p in PERIODS:
        for micro in FEES:
            cache[p, micro, tuple(seq[p, "full"])] = (prior[p, micro, "plurality"], history[p, micro, "plurality"])
        for omit in OMISSIONS[1:]:
            picks = seq[p, omit]
            review_list = reviews(p, tapes[p], picks)
            for micro in FEES:
                k = p, micro, tuple(picks)
                if k not in cache:
                    events, labels, rejects = r.chronological(review_list, r.PERIODS[p][1], "plurality",
                                                              D(micro) / 1000000, rules, tapes[p])
                    base = prior[p, micro, "weekly"]
                    row = r.summarize(p, "plurality", micro, D(base["passive"]), events, labels, rejects, tapes[p])
                    benchmark = {"cash": D(base["cash"]), "sales": int(base["sales"]), "expenses": D(base["expenses"])}
                    r.compare(row, events, benchmark, history[p, micro, "weekly"])
                    cache[k] = row, events
                    computed += 1
                summary, trades = cache[k]
                row = row_keys(summary, omit)
                resolve(row)
                require(not set(omit.split("+")).intersection(t.symbol for t in trades), "forbidden purchase")
                accounts.append(row)
                sales.extend(row_keys(r.sale_row(p, "plurality", micro, t), omit) for t in trades)
    require(len(accounts) == 32 and len(sales) == sum(int(x["sales"]) for x in accounts), "missing rows")
    output = {"Accounts.csv": accounts, "Sales.csv": sales, "Controls.csv": controls, "Survival.csv": tallies(accounts)}
    for filename, rows in output.items():
        c.export(HERE / filename, rows)
    receipt = dict(accounts=len(accounts), unique_priced=computed, reused_alternatives=len(accounts)-computed,
                   reused_full_controls=len(controls), sales=len(sales), missing=sum(int(x["missing"]) for x in accounts),
                   unresolved=sum(int(x["unresolved"]) for x in accounts),
                   inputs={path.relative_to(BASE).as_posix(): pin for path, pin in PINS.items()},
                   price_sha256=digest(HERE / "price.py"),
                   outputs={k: digest(HERE / k) for k in output})
    (HERE / "Receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
