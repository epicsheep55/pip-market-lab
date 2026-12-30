"""Invented pre-entry bars and supplied marks. No price file, sale pricing or simulation."""
from collections import Counter
from fractions import Fraction as F
from itertools import product
from pathlib import Path
from runpy import run_path
import sys

module = run_path(str(Path(__file__).with_name("module.py")))
lib = module["library"]()
iso, money = lib["iso"], lib["money"]
d = lib["hour"]("2026-08-01T00:00Z")
RULE = {k: F(v) for k, v in dict(minimum=".001", maximum=100, step=".001", tick=".01",
                                   quote_min=".1", min_funds=".1", quote_max=100).items()}


def forbidden(*args, **kwargs):
    raise AssertionError("Unexpected archive read or fresh sale calculation")


lib.update(prices=forbidden, liquidate=forbidden, sealed=forbidden)


class Tape(dict):
    def __init__(self):
        super().__init__({d-2: (F(96),)*4, d-1: (F(98),)*4, d: tuple(map(F,(99,102,99,102))),
                          d+1: (F(100),)*4})
        self.reads = Counter()

    def get(self, t):
        assert d-2 <= t <= d+1
        self.reads[t] += 1
        return super().get(t)


def example(window="full", feed="kucoin", micro="0"):
    fixed = F(int(micro), 10**6)
    fields = dict(micro=micro, decision=iso(d), symbol="SOL", entry=iso(d+1), units=".006",
                  buy="100.10", debit=money(F(".6012006")+fixed))
    marks = {}
    for h in (1, 4, 12, 24):
        # First sale uses that hour's open. Later marks preserve an existing
        # stop in the same bar. The checker may never read this future bar.
        if h == 1:
            details = dict(reason="time", raw_exit="102.01", sell="101.90", gross=".01206")
            received = F(".6107886")-fixed
        else:
            details = dict(reason="stop", raw_exit="85.085", sell="84.99", gross="-.08949")
            received = F(".50943006")-fixed
        marks[h] = dict(**fields, feed=feed, horizon=str(h), exit=iso(d+2), **details,
                        credit=money(received), net=money(received-F(fields["debit"])))
    record = dict(window=window, signal=feed, execution=feed, mode="daily", cap=".62", **fields,
                  c2="96", c1="98", o0="99", c0="102", o1="100", marks=marks)
    record.update({k:marks[24][k] for k in ("exit", "reason", "credit", "sell", "net", "gross")})
    return record


def evaluate(cases, tape):
    return module["check"](cases, lib, {"SOL": RULE}, lambda feed: [("SOL", tape)])


def supplied():
    tape = Tape()
    cases = {key:[example(*key)] for key in product(("full", "restart"), ("kucoin", "binance"), ("0", "200"))}
    result = evaluate(cases, tape)
    assert result == {"checked": 8, "unique": 2,
                      "cases": {"|".join(k): {"delay":"0.012", "prior":"0.012"} for k in cases}}
    assert tape.reads == Counter({d-2:2, d-1:2, d:2, d+1:2})
    # The delay has a smaller absolute price gain but a larger percentage.
    assert F(2) < F("2.01") and F(2,98) > F("2.01")/100
    return result


def malformed():
    key = ("full", "kucoin", "0")
    def reject(rows, tape, error=ValueError):
        try:
            evaluate({key:rows}, tape)
        except error:
            return
        raise AssertionError("Invalid comparison accepted")
    count = 0
    for field in ("c2", "c1", "o0", "c0", "o1", "units", "buy", "debit"):
        reject([example() | {field:"1"}], Tape())
        count += 1
    for field in ("gross", "raw_exit", "credit", "horizon", "debit"):
        record = example()
        record["marks"][4][field] = "2"
        reject([record], Tape())
        count += 1
    for time in range(d-2,d+2):
        tape = Tape()
        del tape[time]
        reject([example()], tape, lib["Withheld"])
        count += 1
    incomplete = example()
    del incomplete["marks"][12]
    reject([incomplete], Tape())
    duplicate = example()
    reject([duplicate, duplicate], Tape())
    changed = example()
    changed["marks"][12]["exit"] = iso(d+3)
    reject([changed], Tape())
    return count + 3


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3, 12)
    assert sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
    result = supplied()
    print(result["checked"], "rows,", result["unique"], "price groups,",
          4 * result["checked"], "existing marks,", malformed(), "invalid inputs rejected")
