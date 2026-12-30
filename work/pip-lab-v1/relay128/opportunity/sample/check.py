"""Read-only audit of PIP-433's fixed histories. No order or pricing code."""
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent
IDEAS = HERE.parents[2] / "progress50" / "ideas"
ARMS = {24: ("round47", "PIP-388", 23), 48: ("round61", "PIP-433", 21),
        72: ("round59", "PIP-426", 21)}
START = {"full": datetime(2025, 8, 1, tzinfo=UTC), "restart": datetime(2026, 8, 1, tzinfo=UTC)}
END = datetime(2026, 12, 1, tzinfo=UTC)
HOUR = timedelta(hours=1)
FEEDS = ("kucoin", "binance")
FEES = ("0", "200")
CASES = set(product(START, FEEDS, FEES))
MINIMUM = 100


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def group(path):
    rows = defaultdict(list)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            rows[row["window"], row["feed"], row["micro"]].append(row)
    require(rows.keys() == CASES, path)
    return rows


def check_account(key, hours, reviews, sales, account, summary):
    start = START[key[0]]
    require(len(reviews) == (END - start) // (6 * HOUR), key)
    statuses = Counter(r["status"] for r in reviews)
    require(statuses.keys() <= {"blank", "busy", "late", "close", "open", "bought"}, key)
    for n, r in enumerate(reviews):
        require(datetime.fromisoformat(r["decision"]) == start + n * 6 * HOUR, (key, n))
    funded = [(r["decision"], r["symbol"]) for r in reviews if r["status"] == "bought"]
    require(funded == [(s["decision"], s["symbol"]) for s in sales], (key, "unmatched buys"))
    require(statuses["close"] == int(account["refused_close"]) and
            statuses["open"] == int(account["refused_open"]), (key, "refusals"))
    require(not account["problem"] and all(D(account[f]) == 0 for f in
            ("missing", "unresolved", "outstanding_debit")), (key, "incomplete"))
    require(len(sales) == int(summary["sales"]) == int(account["sales"]), key)
    cash, last_exit, elapsed, stops = D(8), start - HOUR, 0, 0
    flows = Counter()
    for sale in sales:
        choice, entry, exit_time = (datetime.fromisoformat(sale[f]) for f in ("decision", "entry", "exit"))
        require(last_exit < choice and entry == choice + HOUR and entry + hours * HOUR < END, key)
        duration, partial = divmod(exit_time - entry, HOUR)
        require(not partial and 0 <= duration <= hours, key)
        require(sale["reason"] == ("time" if duration == hours else "stop"), key)
        elapsed += duration
        stops += int(sale["reason"] == "stop")
        last_exit = exit_time
        cash += D(sale["credit"]) - D(sale["debit"])
        require(cash == D(sale["settled"]) and
                D(sale["credit"]) - D(sale["debit"]) == D(sale["net"]), key)
        # Include feed, fee, decision, quantity, prices, cap and all cash flows.
        flows[tuple((k, v) for k, v in sale.items() if k not in {"window", "settled"})] += 1
    require(cash == D(account["cash"]) == D(summary["cash"]), key)
    require(stops == int(summary["stops"]) == int(account["stops"]), key)
    require((elapsed, elapsed + stops) == (int(summary["hours_low"]), int(summary["hours_high"])), key)
    return flows, statuses


def compute():
    cases = group(IDEAS / "round61" / "Durations.csv")
    require(all(len(rows) == 3 for rows in cases.values()), "expected 24 comparisons")
    digest, records, statuses = hashlib.sha256(), [], Counter()
    for hours, (name, strategy, line) in ARMS.items():
        folder = IDEAS / name
        plan = (folder / "Plan.md").read_text(encoding="utf-8").splitlines()[line - 1]
        require(f"Each full case must also settle at least {MINIMUM} sales" in plan and
                "Do not replay removed trades or require this supplemental measure" in plan, name)
        for file in ("Plan.md", "Accounts.csv", "Reviews.csv", "Sales.csv"):
            digest.update((folder / file).read_bytes())
        accounts, reviews, sales = (group(folder / f"{f}.csv") for f in ("Accounts", "Reviews", "Sales"))
        for feed in FEEDS:
            paired = []
            for fee in FEES:
                window_flows = {}
                for window in START:
                    key = window, feed, fee
                    summary, = [r for r in cases[key] if int(r["hours"]) == hours]
                    account, = accounts[key]
                    require(summary["strategy"] == strategy, key)
                    window_flows[window], counted = check_account(
                        key, hours, reviews[key], sales[key], account, summary)
                    statuses.update(counted)
                full, restart = window_flows["full"], window_flows["restart"]
                require(not (restart - full), (hours, feed, fee, "unmatched restart"))
                paired.append((full.total(), restart.total(), (full & restart).total()))
            require(paired[0] == paired[1], (hours, feed, "fee-dependent counts"))
            full, restart, repeated = paired[0]
            records.append(dict(hours=hours, feed=feed, full=full, restart=restart, repeated=repeated,
                                full_shortfall=max(0, MINIMUM - full)))
    digest.update((IDEAS / "round61" / "Durations.csv").read_bytes())
    failures = len(FEES) * sum(r["full_shortfall"] > 0 for r in records)
    return dict(
        study="PIP-442 sample audit of PIP-433",
        sources="progress50/ideas/round61/Durations.csv and each cited round's Reviews.csv, Sales.csv, Accounts.csv",
        criteria=[f"progress50/ideas/{name}/Plan.md#L{line}" for name, _, line in ARMS.values()],
        inputs_sha256=digest.hexdigest(),
        rule="All cases must exceed $8, daily and passive SOL. Only full histories require 100 sales and more than $8 after removing the best sale or best coin separately. Month removal is supplemental.",
        window_days={w: (END - d).days for w, d in START.items()},
        each_row_applies_separately_to_micro=[int(f) for f in FEES],
        counts=records, full_cases=len(FEES) * len(records), full_cases_below_minimum=failures,
        restart_sale_rows_repeated=len(FEES) * sum(r["repeated"] for r in records),
        restart_sale_rows_added=0, fresh_paper_sales=0,
        overlap="All sale fields match except window and running settlement balance, within each hold, feed and charge.",
        review_counts_across_simulations=dict(statuses), missing=0, unresolved=0,
        all_full_samples_pass=failures == 0,
        conclusion="Crediting fees on fixed sales cannot change dates, choices, exits, sample size or overlap. Disproof requires 100 or more sales in every full case.")


if __name__ == "__main__":
    require(sys.version_info[:2] == (3, 12), "Use Python 3.12")
    actual = compute()
    require(actual == json.loads((HERE / "Result.json").read_text(encoding="utf-8")), "sample result changed")
    print("Sample audit matched 24 histories.", actual["full_cases_below_minimum"], "full cases below 100.")
