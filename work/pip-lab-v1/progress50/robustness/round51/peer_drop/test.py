"""Synthetic proof checks. Python 3.12 -B -I -S, no schedule search."""
import json
from decimal import Decimal
from fractions import Fraction as F
from pathlib import Path
from runpy import run_path

module = run_path(str(Path(__file__).with_name("module.py")))
bounds, daily, analyze = (module[k] for k in ("_bounds", "_days", "analyze"))


def row(day, amount, hour=1):
    return dict(entry=f"2026-08-{day:02}T{hour:02}:00Z", exit=f"2026-08-{day+1:02}T01:00Z",
                credit=str(Decimal(".50") + Decimal(amount)), debit=".50", net=amount)


mixed = [row(1, ".30"), row(1, "-.25", 19), row(2, ".10")]
days = daily(mixed)
assert days == {"2026-08-01": F(".05"), "2026-08-02": F(".10")}
assert bounds([days], set(days)) == dict(lower=2, individual=2, coverage=2, impossible=False)
flat = daily([row(1, ".25"), row(1, "-.25", 19)])
assert set(flat) == {"2026-08-01"} and bounds([flat], set(flat))["lower"] == 0
assert bounds([{"a": -1}, {}], set()) == dict(lower=0, individual=0, coverage=0, impossible=False)

# Capping either 200% winner prevents one date "covering" two settings.
clipped = [{"a": F(2), "b": F(-1)}, {"a": F(-1), "b": F(2)}]
assert bounds(clipped, set("ab")) == dict(lower=2, individual=1, coverage=2, impossible=False)
# All three scores tie. The fixed first two dates a,b leave c positive in both ledgers.
signed = [dict(book, c=F(1)) for book in clipped]
assert bounds(signed, set("abc"))["lower"] == 2
assert all(sum(book.values()) - book["a"] - book["b"] == 1 for book in signed)
# A setting can have too few eligible gains even if total capped coverage is sufficient.
short = [dict(a=F(1), b=F(1), c=F(1)), dict(a=F(2), b=F(2), d=F(-3))]
assert bounds(short, set("ab")) == dict(lower=None, individual=None, coverage=2, impossible=True)
assert bounds(short, set()) == dict(lower=None, individual=None, coverage=None, impossible=True)
# Exact tenths reach one only at the tenth date. The individual bound dominates here.
many = [{i: F(1) for i in range(10)}, {0: F(2), 1: F(2), 2: F(-3)}]
assert bounds(many, set(range(10))) == dict(lower=10, individual=10, coverage=2, impossible=False)
assert bounds(many[:1], set(range(10)))["coverage"] == 10
cases = {(w, feed, rate): (mixed if feed == "kucoin" else [row(1, ".01")])
         for w in ("full", "restart") for feed in ("kucoin", "binance") for rate in ("0", "200")}
result = json.loads(json.dumps(analyze(cases)))
assert len(result) == 6 and all(v["common"]["impossible"] for v in result.values())
assert all(v["union"]["lower"] == 2 for v in result.values())
print("13 synthetic checks passed")
