"""Read-only reconciliation of the separate readers. Add the first-payment bound."""
import csv
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
PULSE = HERE.parents[1] / "pulse33"


def read(name):
    return json.loads((HERE / name).read_bytes())


def records(folder, period):
    with (HERE / folder).open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    mapping = {"/".join((r["market"], r[period], r["rule"], r["fee"])): r for r in rows}
    assert len(rows) == len(mapping) == 34
    return mapping


def first_payment(names):
    # A bound for only the first possible payment. No subsequent amounts are resized.
    fees = {"Base": "base", "standard": "base", "Stress": "higher", "stress": "higher"}
    values = {}
    source = json.loads((PULSE / "ideas/critic/Check.json").read_bytes())
    for c in source["cases"]:
        if c["capital"] == 40000:
            key = "/".join(("stock", c["period"], c["rule"], c["cost"]))
            values[key] = D(c["monthly"][0]["closing"])
    with (PULSE / "robustness/Months.csv").open(newline="",encoding="ascii") as source:
        for c in csv.DictReader(source):
            if D(c["budget_usd"]) == 40000:
                key = "/".join(("crypto", c["span"], c["strategy"], c["cost"]))
                if key in values:
                    continue
                assert c["month"] == {"Long":"2020-01", "Late":"2024-01"}[c["span"]]
                values[key] = D(c["liquidation_usd"])
                if c["strategy"] == "Fixed":
                    assert D(c["cash_usd"]) == values[key] and c["open_positions"] == "0"
    assert set(values) == names
    results = {}
    for fee in ("base", "higher"):
        subset = {k:v for k,v in values.items() if fees[k.split("/")[-1]] == fee}
        best = max(subset.values())
        results[fee] = dict(cases=len(subset), max_value=format(best, ".2f"),
                            leaders=sorted(k for k,v in subset.items() if v==best),
                            shortfall=format(44000-best, ".2f"),
                            value_less_4000=format(best-4000, ".2f"),
                            reached_44000=sum(x>=44000 for x in subset.values()))
    return results


def verify():
    core = run_path(str(HERE / "horizon.py"))["audit"]()
    assert core == read("Result.json")
    critic = run_path(str(HERE / "independent/audit.py"))["audit"]()
    stored = read("independent/Initial.json")
    # Both 3.12 patch releases are valid. Compare every computed field.
    assert critic.pop("python").startswith("3.12.") and stored.pop("python").startswith("3.12.")
    assert critic == stored
    follow = run_path(str(HERE / "independent/followup.py"))["run"]()["records"]
    starts = records("matched_windows/Starts.csv", "span")
    traced = records("trace_paths/Cases.csv", "period")
    dist = read("distribution/Distribution.json")["paths"]
    assert starts.keys() == traced.keys() == dist.keys()
    assert len(core["complete"]) == len(critic["cases"]) == len(starts) == 34
    for name, row in core["complete"].items():
        k = name.replace("coin/", "crypto/")
        group, period, method, cost = k.split("/")
        j = ".".join((group, period, cost, method))
        crit = critic["cases"][j]
        assert row["m12"] == crit["m12"] == traced[k]["month12"] == starts[k]["closing"] == dist[k]["first12"]["end"]
        assert row["m16"] == crit["m16"] == traced[k]["month16"] == starts[k]["month16"] == dist[k]["first16"]["end"]
        assert row["final"] == crit["end"] == traced[k]["final"] == dist[k]["all"]["end"]
        assert row["pass16"] == (j in follow) == (name in core["month16"])
        if row["pass16"]:
            r, check = core["month16"][name], follow[j]
            assert r["m16_value"] == check["m16_net_value"]
            assert r["m16_cash"] == check["cash"] and r["m16_open_positions"] == check["open_positions"]
            assert r["m16_implied_fee_on_open_marks"] == check["implied_fee_on_open_positions"]
            assert r["m17_28_net"] == check["following_12_change"] == dist[k]["next12"]["net"]
            assert r["m17_to_end_mean"] == check["m16_to_end_mean"]
            assert r["first_later_below_pace"] == check["first_subsequent_miss"]["month"]
            assert r["m1_16_month_end_drawdown_pct"] == dist[k]["first16"]["drawdown_pct"]
            assert r["full_month_end_drawdown_pct"] == crit["month_end_drawdown"]["percent"]
            assert r["full_daily_drawdown_pct"] == crit["published_daily_drawdown_pct"]
    assert len(follow) == 4
    return dict(first_payment_upper_bound=first_payment(set(starts)),
                complete_original_starts=len(starts), month16_reversals_matched=len(follow),
                verification_code_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                original_result_sha256=sha256((HERE / "Result.json").read_bytes()).hexdigest())


if __name__ == "__main__":
    if not (__debug__ and sys.version_info[:2] == (3,12) and sys.flags.isolated
            and sys.flags.dont_write_bytecode and sys.flags.no_site):
        raise SystemExit("Use Python 3.12 -B -I -S")
    result = verify()
    if (HERE/"Check.json").exists():
        assert read("Check.json") == result
    print(json.dumps(result, indent=2, sort_keys=True))
