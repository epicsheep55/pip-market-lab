"""Synthetic comparisons only, Python 3.12 -B -I -S."""
from datetime import datetime, timedelta
from decimal import Decimal as D
import json
from pathlib import Path
from runpy import run_path

analyze = run_path(str(Path(__file__).with_name("module.py")))["analyze"]


def time(h):
    return (datetime(2026, 8, 1) + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00Z")


def trade(d, cents, units="1", stop=None):
    return dict(decision=time(d), symbol="ETH", entry=time(d+1), exit=time(stop or d+73),
                reason="stop" if stop else "time", units=units, debit=".50",
                credit=str(D(".50")+D(cents)/100), net=str(D(cents)/100))


def ledger(statuses, sales):
    reviews = [dict(decision=time(d), symbol="ETH", status=s)
               for d, s in zip([0, 12, 18, 96, 180, 264, 348], statuses.split(), strict=True)]
    return dict(reviews=reviews, sales=sales, cash=str(8 + sum(D(t["net"]) for t in sales)))


def run(k, b):
    result = analyze({("restart", "kucoin", "kucoin", "0"): k, ("restart", "kucoin", "binance", "0"): b})
    return json.loads(json.dumps(result))["restart|kucoin|0"]


k = ledger("bought bought busy bought bought close bought",
           [trade(0, -8, stop=6), trade(12, 4), trade(96, 1), trade(180, -3), trade(348, 7)])
b = ledger("bought busy bought bought bought bought open",
           [trade(0, -9, stop=12), trade(18, -2), trade(96, 3, ".99"), trade(180, -1, "1.00"), trade(264, 5)])
r = run(k, b)
assert (r["matched"], r["identical_terms"], r["changed_terms"]) == (3, 1, 2)
assert r["k_only"] == r["b_only"] == 2
assert D(r["same_delta"]) == D("-.02") and D(r["changed_delta"]) == D("-.01")
assert D(r["k_only_net"]) == D(".11") and D(r["b_only_net"]) == D(".03")
assert D(r["delta"]) == D(".05") and D(run(b, k)["delta"]) == D("-.05")
assert r["changed"][0]["exit_changed"] and r["changed"][1]["size_changed"]
assert r["exclusive"][0]["blocker"]["exit"] == time(12)
assert r["exclusive"][1]["root"] == time(0) and r["exclusive"][1]["blocker"]["decision"] == time(12)
assert [v["cause"] for v in r["exclusive"]] == ["different_exit", "different_exit", "close", "open"]
assert run(k, k)["delta"] == "0" and run(k, k)["exclusive"] == []
for bad in (dict(b, cash="8"), dict(b, reviews=b["reviews"][1:]),
            dict(b, sales=[trade(0, -9, stop=11)] + b["sales"][1:]),
            dict(b, sales=[dict(b["sales"][0], entry=time(2))] + b["sales"][1:]),
            dict(b, sales=b["sales"][:-1])):
    try:
        run(k, bad)
    except ValueError:
        continue
    raise AssertionError("Inconsistent comparison accepted")
print("10 synthetic comparison checks and 5 rejection checks passed")
