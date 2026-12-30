"""PIP-436 handoff to PIP-441. Read only the sealed lookup and study summaries."""
import csv
import hashlib
import io
import json
from decimal import Decimal
from itertools import product
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3] / "progress50"
SOURCES = {
    "lookup/Catalog.json": "f0c4148b67071fc6071a84005b928ca8712c8c1a4494b09f5c6d4ff68854c044",
    "lookup/Linked.json": "592d09a88f0abf526bb70f31b59250bada87532ea6c62853e6fe2903a922e2a4",
    "costs/round19/Review.md": "7a5f53e6d67ebdf443fe2d91a0bac48cb11873543bb76d3bcef0b583a256f084",
    "ops/Seventeenth.json": "c41ac41c2f08b8d191d466dea9249dff52dc6a86af87f220414147b01ecfc77a",
    "ideas/round61/Review.md": "12863e46b37d6a9ca748ab3b6522f5d0b4c38f5b656d88c7853e030bfaad0b85",
    "ideas/round61/Durations.csv": "4fcbdc93608c1e1350706c4471392641f21f0c39c19f6c29f2a33081f2d87fbc",
    "ideas/round61/Agreement.json": "5196d7631b49e0998d108d497fa9cc6f977883530d6b433fc1d794a3f31b8d2f",
    "ideas/round61/critic/Receipt.json": "5124d33f055fd0ec17ddb5dd73c46cd2b96e357ad5a110b114495d9da037d3fa",
}


def proof():
    checks = 0

    def check(ok, label):
        nonlocal checks
        if not ok:
            raise ValueError(label)
        checks += 1

    data = {}
    for name, pin in SOURCES.items():
        raw = (ROOT / name).read_bytes()
        check(hashlib.sha256(raw).hexdigest() == pin, name)
        data[name] = json.loads(raw) if name.endswith(".json") else raw.decode("utf-8")

    catalog, lookup = data["lookup/Catalog.json"], data["lookup/Linked.json"]
    check(lookup["catalog"] == SOURCES["lookup/Catalog.json"], "lookup release")
    check(catalog["accounts"] == {"daily": 244, "continuation": 40, "new": 0}
          and sum(catalog["accounts"].values()) == lookup["proof"]["rows"], "indexed results")
    refs = {r["period"]: r for r in catalog["registry"] if r["label"] == "plurality"}
    check(refs["early"]["signature"] != refs["later"]["signature"], "calendar changed")
    seen, cash = set(), {}
    for sample in lookup["examples"]:
        period, rule = sample["period"], sample["rule"]
        ref = refs[period]
        p = sample["proposals"]
        first, near, copy = (p[k] for k in ("a_first", "b_alternate", "c_renamed"))
        check(first["fingerprint"] == ref["signature"] and first["scope"] == ref["scope"] == "all"
              and first["period"] == period and first["fee"] == 200 and first["exit_rule"] == rule,
              "exact original conditions")
        check(copy["keeper"] == "a_first" and copy["fingerprint"] == first["fingerprint"]
              and not copy["recorded"] and not copy["references"], "rename adds no score")
        check(near["review_group"] == first["review_group"] and first["picks"] == near["picks"] + 1
              and near["fingerprint"] != first["fingerprint"] and not near["references"]
              and not near["recorded"], "similar nominations only share review")
        if rule == "new":
            check(not ref[rule] and not first["references"] and not first["recorded"]
                  and sample["cash"] is None, "new exit has no archived balance")
        else:
            check(first["references"] == [ref[rule]["200"]] and first["recorded"] == ["plurality"],
                  "separate exit reference")
            if period == "later":
                check(first["picks"] == 937, "later nomination count")
                cash[rule] = sample["cash"]
        seen.add((period, rule))
    check(len(lookup["examples"]) == len(seen) == 6, "two periods and three exit types")
    record = data["costs/round19/Review.md"]
    check("937 picks across 2,056 later decisions" in record, "matched decision calendar")
    for rule, sales in (("daily", 210), ("continuation", 138)):
        check(f"| {sales} | ${cash[rule]} |" in record, "confirmed " + rule)
    check(Decimal(cash["continuation"]) - Decimal(cash["daily"]) == Decimal("0.312798238136"),
          "exit counterexample")

    folder = "ideas/round61/"
    ops = data["ops/Seventeenth.json"]
    for file in ("Agreement.json", "Review.md", "Durations.csv"):
        check(ops["inputs"][folder + file] == SOURCES[folder + file], file)
    check("identical weak-hour nominations" in data[folder + "Review.md"], "same nominations")
    rows = list(csv.DictReader(io.StringIO(data[folder + "Durations.csv"])))
    grid = {(r["window"], r["feed"], r["micro"], r["hours"]): r for r in rows}
    axes = (("full", "restart"), ("kucoin", "binance"), ("0", "200"), ("24", "48", "72"))
    check(len(rows) == 24 and set(grid) == set(product(*axes)), "distinct history terms")
    for window, feed, fee in product(*axes[:3]):
        counts = [int(grid[window, feed, fee, h]["sales"]) for h in axes[3]]
        check(counts[0] > counts[1] > counts[2], "holding time changes funded sales")
    for window, feed, hours in product(axes[0], axes[1], axes[3]):
        base, extra = [grid[window, feed, fee, hours] for fee in axes[2]]
        check(base["sales"] == extra["sales"] and Decimal(base["cash"]) != Decimal(extra["cash"]),
              "equal counts do not merge charges")

    agreement, critic = data[folder + "Agreement.json"], data[folder + "critic/Receipt.json"]
    check(agreement["independent"] == SOURCES[folder + "critic/Receipt.json"]
          and critic["files"] == agreement["critic"], "independent receipt")
    check(agreement["hold_hours"] == 48 and agreement["independent"] != agreement["primary"],
          "separate verification")
    midpoint = {f"{w}|{f}|{m}": int(r["sales"]) for (w, f, m, h), r in grid.items() if h == "48"}
    check(set(midpoint) == set(agreement["comparisons"]), "same reviewed cases")
    for case, count in midpoint.items():
        check(agreement["comparisons"][case]["counts"]["bought"] == count, "same funded count")
    for key, count in (("Accounts", len(midpoint)), ("Sales", sum(midpoint.values())), ("Reviews", 9744)):
        check(agreement["verified"][key] == critic["sizes"][key + ".csv"] == count,
              "one verified " + key + " count")
    check(ops["simulated_sales"]["48"] == sum(midpoint.values()) == 526, "no duplicate sales")
    check(sum(v for k, v in midpoint.items() if k.startswith("restart|"))
          == critic["reuse"]["repeated_bought"] == 78, "overlap adds no fresh sample")
    check(agreement["new_market_evidence"] == agreement["new_quote_pairs"] == ops["verified_trades"] == 0,
          "no forward observations")
    return {
        "decision": "Share review of matching nominations. Reuse a score only for identical dated choices, scope, prices, timing, sizing, stop, costs, exit, horizon and initial state.",
        "disproof": "The same 937 picks closed 210 daily sales and 138 continuation sales. Even equal sale counts at two fee levels gave different balances.",
        "next_test": "Challenge PIP-441 with a renamed copy, a one-pick omission, changed exit, fee or restart, and an independent copy of the same history. Only the exact copy can reuse its prior result.",
        "checks": checks,
        "claims": {
            "later_cash_at_200": cash,
            "full_kucoin_base_sales_by_hours": {h: int(grid["full", "kucoin", "0", h]["sales"]) for h in axes[3]},
            "histories_at_48_hours": len(midpoint),
            "reviewed_sales_at_48_hours": sum(midpoint.values()),
            "overlapping_restart_sales_at_48_hours": critic["reuse"]["repeated_bought"],
            "additional_histories_from_independent_review": 0,
            "new_market_evidence": agreement["new_market_evidence"],
        },
    }
