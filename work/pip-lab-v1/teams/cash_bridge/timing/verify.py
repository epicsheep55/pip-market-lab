"""Post-run cross-check of the saved timing results. No simulator imports."""
import csv
from collections import Counter, defaultdict
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
MAIN = HERE.parent
LIMIT = D("0.00001")
FIELDS = ("start", "strategy", "cost", "contribution")
VARIANT = (*FIELDS, "deadline", "refill", "absent", "first_absent")


def sha(file):
    return sha256(file.read_bytes()).hexdigest()


def read(file):
    with file.open("r", newline="", encoding="ascii") as stream:
        yield from csv.DictReader(stream)


def key(record, columns):
    return tuple(record[k] for k in columns)


def require(truth, label):
    if not truth:
        raise ValueError(label)


def match(our, theirs, mapping, stats):
    for left, right in mapping.items():
        a, b = our[left], theirs[right]
        if left in ("month", "first_short", "due", "release_day"):
            require(a == b, (left, a, b))
        else:
            delta = abs(D(a) - D(b))
            require(delta < LIMIT, (left, a, b))
            stats["max_usd_difference"] = max(stats["max_usd_difference"], delta)
        stats["fields"] += 1


def controls():
    require(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "use Python 3.12 -B")
    receipts = json.loads((HERE / "Receipt.json").read_bytes())
    require(sha(HERE / "Seal.json") == receipts["inputs_sha256"], "check timing seal")
    for file, expected in receipts["files"].items():
        require(sha(HERE / file) == expected, file)
    lead = json.loads((MAIN / "Summary.json").read_bytes())
    for file in ("Months.csv", "Accounts.csv"):
        require(sha(MAIN / file) == lead["files"][file], file)
    stats = Counter()
    paths = {}
    partial = Counter()
    for r in read(HERE / "Cases.csv"):
        ident = key(r, VARIANT)
        require(ident not in paths, "duplicate case")
        paths[ident] = r
        due = int(r["bills"]) * 4000
        pay = int(r["contribution"])
        supplied = 40000+60*pay
        income = (int(r["bills"])-int(r["absent"]))*pay
        require(supplied == D(r["supplied"]) and income == D(r["income"]), "external income")
        require(due == D(r["paid"])+D(r["gap"]), "total due")
        require(abs(D(r["wealth"])-D(r["portfolio"])-D(r["carry"])-D(r["pending"])) < LIMIT, "assets")
        require(abs(D(r["wealth"])+D(r["paid"])-supplied-income-
                    D(r["gains_saving"])-D(r["gains_spending"])) < LIMIT, "outside cash and gain")
        require(D(r["allocated_spending"]) == D(r["released_spending"])+D(r["pending"]), "release")
        if r["deadline"] == "opening":
            has_first = (r["first_absent"] != ("2022-01" if r["start"] == "2017-01" else "2026-01"))
            require(D(r["second_paid"]) == pay*int(has_first) < 4000 and
                    D(r["first_paid"]) == D(r["initial_reserve"]), "opening bound")
            partial[r["initial_reserve"]] += 1
    require(len(paths) == 11568 and sum(partial.values()) == 5784, "path count")

    calendar = defaultdict(list)
    for row in read(MAIN.parents[1] / "multi_asset/Adjusted.csv"):
        calendar[row["Date"][:7]].append(row["Date"])
    months = [m for m in calendar if "2022-01" <= m <= "2026-06"]
    groups = defaultdict(dict)
    for ident, r in paths.items():
        groups[ident[:-1]][r["first_absent"]] = r
    windows = {}
    for row in read(HERE / "Windows.csv"):
        group = key(row, VARIANT[:-1])
        require(group not in windows, "duplicate group")
        windows[group] = row
        duration = int(row["absent"])
        dates = months if row["start"] == "2017-01" else months[-6:]
        schedule = dates[:len(dates)-duration+1] if duration else [""]
        require(set(schedule) == set(groups[group]), "interruption calendar mismatch")
        records = [groups[group][m] for m in schedule]
        worst = max(records, key=lambda rr: D(rr["gap"]))
        require(row["worst_start"] == worst["first_absent"] and row["worst_gap"] == worst["gap"] and
                int(row["all_paid"]) == sum(D(x["gap"]) == 0 for x in records), "aggregation")
    require(len(windows) == len(groups) == 624, "group count")

    # Independent cash test. Aggregate missed dollars equal the greatest excess
    # of all bills due so far over cumulative resources available by that date.
    traces = defaultdict(list)
    for r in read(HERE / "Traces.csv"):
        traces[key(r, VARIANT)].append(r)
    for ident, rows in traces.items():
        case = paths[ident]
        resources = D(case["initial_reserve"])
        unpaid = allocated = D(0)
        require(len(rows) == int(case["bills"]) and ident[-1] == windows[ident[:-1]]["worst_start"],
                "trace length or selection")
        for n, row in enumerate(rows, 1):
            dates = calendar[row["month"]]
            expected = dates[0] if case["deadline"] == "opening" else dates[-1]
            require(row["due"] == expected and D(row["released"]) == allocated, "trace order")
            require(row["release_day"] == (dates[3] if allocated else "") and
                    row["income_day"] == (dates[-1] if D(row["income"]) else ""), "receipt date")
            receipts = allocated + D(row["income"])
            accessible = resources + (receipts if case["deadline"] == "month_end" else 0)
            peak_short = max(unpaid, n*4000 - accessible)
            require(peak_short - unpaid == D(row["gap"]), "peak cumulative cash gap")
            resources += receipts
            allocated = D(row["allocated"])
            unpaid = peak_short
            stats["trace_dates_checked"] += 1
        require(unpaid == D(case["gap"]) and allocated == D(case["pending"]) and
                D(case["paid"])+D(case["carry"]) == resources, "trace totals")
    require(len(traces) == 624 and stats["trace_dates_checked"] == 19872, "trace coverage")

    lead_paths = {}
    for ident, r in paths.items():
        if r["deadline"] != "month_end" or r["refill"] != "4000":
            continue
        first = "2022-01" if r["start"] == "2017-01" else "2026-01"
        if r["first_absent"] not in ("", first):
            continue
        shock = ("steady", "first", "consecutive")[int(r["absent"])]
        lead_paths[(*ident[:4], shock)] = r
    require(len(lead_paths) == 156, "main overlap")
    account_fields = dict(bills="spend_months", complete="full", first_short="first_miss",
                          first_paid="first_bill", final_paid="last_bill", gap="gap", paid="paid",
                          supplied="supplied", income="income", initial_reserve="prefunded",
                          switch_wealth="switch_wealth", gains_saving="saving_gain", gains_spending="phase_gain",
                          fees="fees", allocated_spending="phase_allocated", released_spending="phase_released",
                          portfolio="final_cash", carry="carry", pending="pending", wealth="final_wealth",
                          wealth_change="wealth_change")
    for row in read(MAIN / "Accounts.csv"):
        link = key(row, (*FIELDS, "shock"))
        if row["policy"] != "bridge" or row["omit"] != "none" or link not in lead_paths:
            continue
        match(lead_paths.pop(link), row, account_fields, stats)
        stats["accounts"] += 1
    require(not lead_paths, "unmatched account")

    savings = {key(r, (*FIELDS, "n")): r for r in read(HERE / "Funding.csv")}
    steady = {key(r, (*FIELDS, "n")): r for ident, rows in traces.items() for r in rows
              if ident[4:7] == ("month_end", "4000", "0")}
    common = dict(month="month", gain="gain", fees="fees", buys="buys", sales="sales",
                  full_sales="full_sales", allocated="allocated", released="released", release_day="release_day")
    for row in read(MAIN / "Months.csv"):
        if (row["policy"], row["shock"], row["omit"]) != ("bridge", "steady", "none"):
            continue
        link = key(row, (*FIELDS, "n"))
        if link in savings:
            mapping = dict(common, opening="opening", deposit="deposit", supplied="supplied",
                           closing="closing", household="carry")
            match(savings.pop(link), row, mapping, stats)
            stats["saving_rows"] += 1
        if link in steady:
            mapping = dict(common, due="deadline", opening_portfolio="opening", closing_portfolio="closing",
                           opening_household="carry_open", carry="carry", income="income", paid="paid", gap="gap")
            match(steady.pop(link), row, mapping, stats)
            stats["spending_rows"] += 1
    require(not savings and not steady, "unmatched month")
    stats["max_usd_difference"] = str(stats["max_usd_difference"])
    return dict(scope="Saved timing ledger checks and overlap with the separate main PIP-281 replay.",
                verifier=sha(HERE / "verify.py"), timing_receipt=sha(HERE / "Receipt.json"),
                main_inputs={p: lead["files"][p] for p in ("Accounts.csv", "Months.csv")},
                opening_second_short_by_initial_reserve=partial, cases=len(paths), groups=len(groups),
                mismatches=0, tolerance_usd=str(LIMIT), checks=stats)


if __name__ == "__main__":
    result = (json.dumps(controls(), indent=2, sort_keys=True)+"\n").encode("ascii")
    target = HERE / "Checks.json"
    if not target.exists():
        with target.open("xb") as stream:
            stream.write(result)
    require(result == target.read_bytes(), "prior result differs")
    print(result.decode("ascii"))
