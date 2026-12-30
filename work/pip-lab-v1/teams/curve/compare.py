"""Produce compact PIP-14 comparisons and reproducible micro-USDT ledger proof."""
import argparse
import csv
from io import StringIO
import json
from curve import (BASE, CORE, PLAN, ROOT, Prices, Settings, U, digest,
                   replay, require, restart_case, shock, target)

EXAMPLES = (8, 16, 100, 1_000, 10_000, 100_000)


def money(x):
    sign = "-" if x < 0 else ""
    x = abs(x)
    return f"{sign}{x // U}.{x % U:06d}"


def table(rows, nonmoney):
    out = StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: money(v) if k not in nonmoney and type(v) is int else v
                         for k, v in row.items()})
    return out.getvalue().encode()


def encode(doc):
    return (json.dumps(doc, sort_keys=True, allow_nan=False, separators=(",", ":"))+"\n").encode()


def source():
    prior = CORE / "results.json"
    require(digest(prior) == BASE and digest(ROOT/"Plan.md") == PLAN, "source changed")
    data = json.loads(prior.read_bytes())
    for relative, identity in data["inputs_sha256"].items():
        require(digest(CORE/relative) == identity, "original input changed")
    return data


def compare():
    original = source()
    prices = Prices.validated()
    traces = json.loads((CORE/"trace.json").read_bytes())["events"]
    controls = {}
    for r in original["rows"]:
        key = r["start"], r["scenario"], r["window"]
        controls.setdefault(key, {})[r["policy"]] = r
    pairs = []
    csv_rows = []
    strict_count = equal_count = 0
    for (initial, scenario, window), control in controls.items():
        start, end = original["windows_utc_end_exclusive"][window]
        s = Settings(**original["settings"][scenario])
        b = replay(prices, start, end, initial, s)
        strict = replay(prices, start, end, initial, s, strict=True)
        actual = b.result()
        admitted = strict.result()
        old = control["early_cash"]
        mismatches = {k: [old[k], actual[k]] for k in actual
                      if k != "policy" and actual[k] != old[k]}
        if not mismatches:
            equal_count += 1
        equal_trace = None
        if window == "full" and scenario == "base":
            equal_trace = traces[f"{initial // U}/early_cash"] == b.trace
        blocked = control["legacy_cap"]
        gate_fields = ["cash", "fees_paid", "growth_sales", "growth_entry_blocks", "final_mark"]
        strict_match = all(admitted[k] == blocked[k] for k in gate_fields)
        require(strict_match and admitted["growth_sales"] == 0 and admitted["cash"] == initial,
                "unchanged cap gave inconsistent results")
        strict_count += strict_match
        require(b.ratchet.high <= b.peak and b.sealed == b.ratchet.minimum,
                "invalid peak treatment")
        require(not b.ledger.spent and not b.ledger.net and not b.lots,
                "unexpected income or outstanding position")
        require(all(delta["sweep"] >= 0 and delta["prior_high"] < delta["settled_high"]
                    for delta in b.transitions), "invalid settlement list")
        balances = {p: r["final_mark"] for p, r in control.items()}
        pairs.append(dict(start=initial, scenario=scenario, window=window,
                          result=actual, strict_result=admitted, controls=balances,
                          settled_high=b.ratchet.high, high_transitions=b.transitions,
                          old_early_differences=mismatches, same_primary_trace=equal_trace,
                          same_gate_outcome=strict_match))
        csv_rows.append(dict(start=initial, scenario=scenario, window=window,
                             final=actual["final_mark"], net_high=b.ratchet.high,
                             marked_peak=b.peak, locked=b.sealed, quarantined=b.quarantine,
                             max_decline_pct=actual["max_drawdown_pct"], sales=actual["growth_sales"],
                             sweeps=actual["sweeps"], restarts=actual["restarts"],
                             gate_entry_blocks=admitted["growth_entry_blocks"],
                             strict_locked=strict.sealed, strict_growth=strict.g,
                             prior_equal=not mismatches, **balances))
    require(len(pairs) == 44 and strict_count == 44, "incorrect grid")
    synthetic = [shock(start*U, win) for start in EXAMPLES for win in (False, True)]
    restarts = dict(no_income=restart_case(1_000*U, False),
                    surplus=restart_case(1_000*U),
                    new_high=restart_case(100*U, cross_high=True))
    # At a synthetic price of $100, 0.10 units exactly survive a 50% gap at $5 gross.
    minimum_ticket = 10_020_000
    minimum_high = -(-(minimum_ticket**2) // (8*U))
    require(not shock(minimum_high-1, False)["sale_permitted"] and
            shock(minimum_high, False)["sale_permitted"], "50% gap boundary")
    sources = {name: digest(ROOT / name) for name in (
        "Plan.md", "curve.py", "compare.py", "../research/Decision.md",
        "../research/Capital-checks.json", "../core/results.json", "../core/trace.json",
        "../core/ledger.py", "../core/replay.py", "../core/data/hourly.py",
        "../core/data/manifest.json", "../core/Protocol.md")}
    doc = dict(question="PIP-14", units="money integer micro-USDT, price and token quantities scale 1e8",
               source_sha256=sources, inputs="../core/data/manifest.json",
               markets="six common hourly USDT series July 2024 through July 2026",
               windows=original["windows_utc_end_exclusive"], scenarios=original["settings"],
               equivalent_outcomes=equal_count, matching_unchanged_gates=strict_count,
               comparisons=pairs, synthetic=synthetic, artificial_restart_tests=restarts,
               minimum_high_clean_50pct_gap=minimum_high, minimum_ticket_50pct_gap=minimum_ticket,
               synthetic_prices=dict(buy=100, gain_sale=125, gap_only_sale=50,
                                     post_gain_entry=125, post_gain_gap_sale=62.5))
    print("Completed", len(pairs), "paired profiles, early matches", equal_count,
          "gate matches", strict_count, "trace matches",
          sum(v["same_primary_trace"] is True for v in pairs))
    print("Cases differing from early", [(p["scenario"], p["window"], p["start"],
          p["old_early_differences"]) for p in pairs if p["old_early_differences"]])
    return {"proof.json": encode(doc),
            "comparison.csv": table(csv_rows, {"sales", "sweeps", "restarts", "gate_entry_blocks",
                                               "max_decline_pct"}),
            "ledger.csv": table(synthetic, {"gain_entry_units_1e8", "units_1e8"})}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    for filename, payload in compare().items():
        p = ROOT / filename
        if options.check:
            require(p.read_bytes() == payload, filename + " differs")
        else:
            p.write_bytes(payload)

