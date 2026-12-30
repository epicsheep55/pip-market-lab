"""PIP-436 review of PIP-442. Count invariants only, with no cost scenario pricing."""
import csv
import json
from hashlib import sha256
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3] / "progress50"
OPS = "ops/Seventeenth.json"
COUNTS = "evidence/round61/Result.json"
HOLDS = "ideas/round61/Durations.csv"
SOURCES = {
    OPS: "c41ac41c2f08b8d191d466dea9249dff52dc6a86af87f220414147b01ecfc77a",
    COUNTS: "a042b68970ef4c02b5f0592d38ba1e2b78ecb27ba61d2da2f45654d080d5b9d7",
    HOLDS: "4fcbdc93608c1e1350706c4471392641f21f0c39c19f6c29f2a33081f2d87fbc",
}


def proof():
    checks = 0

    def check(condition, reason):
        nonlocal checks
        if not condition:
            raise ValueError(reason)
        checks += 1

    def load(name):
        with (ROOT / name).open("rb") as source:
            raw = source.read(32769)
        check(len(raw) <= 32768 and sha256(raw).hexdigest() == SOURCES[name], name)
        return raw.decode("utf-8")

    ops = json.loads(load(OPS))
    for name in (COUNTS, HOLDS):
        check(ops["inputs"][name] == SOURCES[name], "review does not cover " + name)
    evidence = json.loads(load(COUNTS))
    rows = list(csv.DictReader(load(HOLDS).splitlines()))
    sales = {(r["window"], r["feed"], int(r["micro"]), int(r["hours"])): int(r["sales"])
             for r in rows}
    feeds = {"kucoin": (148, 114, 91), "binance": (143, 110, 89)}
    keys = {(window, feed, fee, hours) for window in ("full", "restart")
            for feed in feeds for fee in (0, 200) for hours in (24, 48, 72)}
    check(len(rows) == len(keys) and sales.keys() == keys, "missing or duplicate history")
    gate = evidence["threshold"]
    check(evidence["study"] == "PIP-432" and evidence["original"] == "PIP-426"
          and gate["threshold"] == 100, "wrong historical sale test")
    cases = {(r["feed"], r["micro_per_leg"]): r for r in gate["cases"]}
    check(len(gate["cases"]) == len(cases) == 4, "wrong number of three-day cases")
    short = {}
    for feed, expected in feeds.items():
        for fee in (0, 200):
            label = f"{feed}|{fee}"
            totals = tuple(sales["full", feed, fee, h] for h in (24, 48, 72))
            check(totals == expected, label + " full sales")
            n, repeated = totals[-1], sales["restart", feed, fee, 72]
            case = cases[feed, fee]
            overlap = evidence["full_vs_restart"][label]
            check(n == case["full"]["timed"] + case["full"]["stops"]
                  == case["full"]["settled"] == overlap["full"] == overlap["distinct_flows"],
                  label + " settled count")
            check(repeated == case["repeated_paths"] == case["restart"]["settled"]
                  == overlap["restart"] == overlap["matching_flows"], label + " repeated sales")
            check(n + repeated == case["invalid_stacked_count"] == 105 and case["false_pass"] is True,
                  label + " invalid stacking")
            gap = gate["threshold"] - n
            check(gap > 0 and gap == case["gap"] == overlap["full_gap_to_100"]
                  and case["meets_minimum"] is False, label + " fixed shortfall")
            short[label] = {"historical_sales": n, "shortfall": gap, "repeated_on_restart": repeated}
    check(sum(c["repeated_on_restart"] for c in short.values()) == ops["repeated_three_day_sales"] == 60,
          "restart overlap")
    check(evidence["official"] == {"required": 100, "verified_trades": 0, "credit_added": 0,
                                   "new_market_evidence": 0, "live_authority": False}, "fresh evidence")
    check(ops["step_credit"] == ops["verified_trades"] == 0 and ops["live_authority"] is False
          and ops["strategy_accepted"] is False, "official status")
    return {
        "decision": "Keep PIP-442 as historical sensitivity only. Fixed sales preclude an all-history pass.",
        "disproof": "At both fees the three-day histories have 91 KuCoin and 89 Binance sales. "
                    "The apparent 105 on each feed includes repeated sales. Changing a cost entry "
                    "cannot create a missing purchase or close. Reconsidering affordability or "
                    "changing units, fills or exit dates would test a different history.",
        "next_test": "For an observed cost claim, independently match a fresh eligible market, "
                     "same-size buy and sell quotes and itemized cost evidence under the frozen terms. "
                     "Count only new independently verified paper closes toward the separate 100.",
        "checks": checks,
        "claims": {
            "historical_minimum_per_full_case": gate["threshold"],
            "hours_below_minimum": [72],
            "three_day_by_feed_and_micro_per_leg": short,
            "observed_costs": "Removing a modeled charge supplies no quote, receipt or measured saving. "
                              "The original modeled results remain unchanged.",
            "official": evidence["official"],
        },
    }
