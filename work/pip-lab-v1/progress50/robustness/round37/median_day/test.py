"""Synthetic values only. All rows intentionally omit subsequent holding marks."""
import json
from fractions import Fraction as F
from pathlib import Path
import runpy

analyze = runpy.run_path(str(Path(__file__).with_name("module.py")))["analyze"]
key = ("full", "kucoin", "0")


def row(symbol, c2, c1, o1, q="0.001"):
    return dict(symbol=symbol, decision="d" + symbol, units=q,
                c2=str(c2), c1=str(c1), o1=str(o1))


def summary(*rows):
    return json.loads(json.dumps(analyze({key: rows})))["|".join(key)]


a, b = row("BTC", 100, 100, 110), row("ZEC", 100, 105, 105, "0.005")
mixed = summary(a, b)
m = mixed["all"]
assert m["n"] == 2 and F(m["prior"]) == F(".025") and F(m["delay"]) == F(".01")
assert m["prior_pct"] == "2.5" and m["delay_pct"] == "5"
assert m["delay_dominates_pct"] and not m["delay_dominates_dollars"]
assert m["positive_to_nonpositive"] == m["nonpositive_to_positive"] == 1
assert m["positive_to_negative"] == m["negative_to_positive"] == 0
for name in ("prior", "delay", "delta"):
    assert F(m[name]) == F(mixed["zec"][name]) + F(mixed["other"][name])

tie = summary(row("BTC", 4, 6, 9))
assert tie["all"]["return_tied"] == 1 and not tie["all"]["delay_dominates_pct"]
assert tie["all"]["delay_dominates_dollars"] and tie["all"]["positive_delay_beats_prior"] == 0
assert tie["zec"]["n"] == 0 and tie["zec"]["delay_pct"] is None
reverse = summary(row("SOL", 2, 1, 2), row("ZEC", 2, 4, 2))["all"]
assert reverse["positive_to_negative"] == reverse["negative_to_positive"] == 1
assert reverse["return_higher"] == reverse["return_lower"] == 1
assert reverse["positive_delay_beats_prior"] == reverse["positive_prior_beats_delay"] == 1
loss = summary(row("ETH", 8, 4, 3))["all"]
assert loss["return_higher"] == 1 and loss["positive_delay_beats_prior"] == 0
assert not loss["delay_dominates_pct"] and not loss["delay_dominates_dollars"]
for bad in ((a, a), (dict(a, c1="0"),), (dict(a, o1=""),), (dict(a, units="-1"),)):
    try:
        summary(*bad)
    except ValueError:
        pass
    else:
        raise AssertionError("invalid cohort accepted")
print("Four synthetic cohort comparisons and four invalid-input checks passed")
