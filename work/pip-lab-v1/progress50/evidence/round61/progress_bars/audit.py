"""Count historical closes in each account, preserving the frozen full-case minimum."""
from collections import Counter
from hashlib import sha256
from pathlib import Path


PLAN = Path(__file__).resolve().parents[3] / "ideas/round59/Plan.md"
PLAN_HASH = "7bc43ebe0ec380c7698dbd65c1b893549b036ebce1e3bb77609fa4819e6a8a89"
THRESHOLD = 100
CASES = [(feed, fee) for feed in ("kucoin", "binance") for fee in ("0", "200")]


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _case(row):
    return row["window"], row["feed"], row["micro"]


def proof(sales, reviews, accounts, agreement):
    plan = PLAN.read_bytes()
    _require(sha256(plan).hexdigest() == PLAN_HASH and
             f"Each full case must also settle at least {THRESHOLD} sales" in plan.decode(),
             "Changed full-case minimum or plan")
    _require(agreement["study"] == "PIP-426" and agreement["accepted_for_live_use"] is False
             and agreement["passed"] is False, "Unexpected historical scope")
    for key in ("new_market_evidence", "new_quote_pairs", "missing", "unresolved"):
        _require(type(agreement[key]) is int and agreement[key] == 0, key)
    for key, rows in (("Sales", sales), ("Reviews", reviews), ("Accounts", accounts)):
        total = agreement["verified"][key]
        _require(type(total) is int and total == len(rows), f"{key} total")

    account = {_case(row): row for row in accounts}
    expected = {(w, *case) for case in CASES for w in ("full", "restart")}
    _require(len(account) == len(accounts) and set(account) == expected, "Account identity")
    slots, bought = set(), set()
    for row in reviews:
        slot = (*_case(row), row["decision"])
        _require(_case(row) in account and slot not in slots, "Ambiguous review")
        slots.add(slot)
        if row["status"] == "bought":
            bought.add((*slot, row["symbol"]))

    paths = {case: set() for case in expected}
    for row in sales:
        case = _case(row)
        path = tuple(row[k] for k in ("decision", "symbol", "entry", "exit", "reason"))
        choice = (*case, *path[:2])
        _require(choice in bought, "Duplicate sale or no matching purchase")
        bought.remove(choice)
        _require(all(path) and path[-1] in {"stop", "time"}, "Unrecognized close")
        paths[case].add(path)
    _require(not bought, "Unmatched purchase")

    counts = {}
    for case, row in account.items():
        _require(row["missing"] == row["unresolved"] == row["outstanding_debit"] == "0"
                 and row["problem"] == "", "Unsettled case")
        exits = Counter(path[-1] for path in paths[case])
        settled = exits["time"] + exits["stop"]
        _require(row["sales"] == str(settled) and row["stops"] == str(exits["stop"]),
                 "Close counts disagree")
        counts[case] = dict(timed=exits["time"], stops=exits["stop"], settled=settled)

    results = []
    for feed, fee in CASES:
        full, restart = ("full", feed, fee), ("restart", feed, fee)
        _require(paths[restart] <= paths[full], "Restart contains an unmatched path")
        n, extra = counts[full]["settled"], counts[restart]["settled"]
        results.append(dict(
            feed=feed, micro_per_leg=int(fee), full=counts[full], restart=counts[restart],
            gap=max(0, THRESHOLD-n), meets_minimum=n >= THRESHOLD,
            repeated_paths=len(paths[full] & paths[restart]),
            invalid_stacked_count=n+extra, false_pass=n < THRESHOLD <= n+extra,
        ))
    return dict(
        threshold=THRESHOLD, cases=results,
        full_passes=sum(r["meets_minimum"] for r in results),
        false_passes=sum(r["false_pass"] for r in results),
        basis="Count each settled stop or timed sale once within its original full feed and fee. "
              "Restarts reset the account and repeat paths. Their sales cannot fill a gap.",
        fresh_required=THRESHOLD, verified_trades=0, official_credit=0, live_authority=False,
    )
