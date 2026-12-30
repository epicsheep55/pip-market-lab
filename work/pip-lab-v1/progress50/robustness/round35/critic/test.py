"""Synthetic bars only. Does not call analyze or open an archived price series."""
from copy import deepcopy
from fractions import Fraction as F
from pathlib import Path
from runpy import run_path
import sys

module = run_path(str(Path(__file__).with_name("module.py")))
lib = module["library"]()
iso = lib["iso"]
d = lib["hour"]("2026-08-01T00:00Z")
entry = d + 1
RULE = {key: F(value) for key, value in dict(minimum=".001", maximum=100, step=".001",
         tick=".01", quote_min=".10", min_funds=".1", quote_max=100).items()}
FLAT = (F(100),) * 4
TOUCH = (F(100), F(100), F("85.085"), F(100))
GAP = (F(80),) * 4
NORMAL = ("99.90", ".5986006", "-.0028", "0")
TRIGGER = ("84.99", ".50923006", "-.09217054", "-.08949")
LOW_OPEN = ("79.92", ".47884048", "-.12256012", "-.12")


def fixture(event=None, bar=None, repeated=False):
    tape = {t: FLAT for t in range(d-1, entry+25)}
    if event is not None:
        tape[entry+event] = bar
    marks = {}
    for h in (1, 4, 12, 24):
        stopped = event is not None and event < h
        values = NORMAL
        if stopped:
            values = LOW_OPEN if bar == GAP else TRIGGER
        elif event == h and bar == GAP:
            values = LOW_OPEN
        marks[h] = dict(exit=iso(entry+(event if stopped else h)), reason="stop" if stopped else "time",
                        sell=values[0], credit=values[1], net=values[2], gross=values[3])
    row = dict(window="full", signal="kucoin", execution="kucoin", mode="daily", micro="200",
               decision=iso(d), symbol="SOL", entry=iso(entry), cap=".62", units=".006", buy="100.10",
               debit=".6014006", settled=lib["money"](8+F(marks[24]["net"])), marks=marks, **marks[24])
    cases = {("full", "kucoin", "200"): [row]}
    if repeated:
        cases["restart", "kucoin", "200"] = [deepcopy(row) | {"window": "restart"}]
    return cases, tape


def check(cases, tape):
    return module["check_cases"](cases, lib, {"SOL": RULE}, lambda feed: [("SOL", tape)])


def reject(cases, tape, expected=ValueError):
    try:
        check(cases, tape)
    except expected as error:
        if expected is lib["Withheld"]:
            assert error.debit == F(".6014006")
        return
    raise AssertionError("Mismatch did not withhold the result")


def test():
    # A threshold low on an intended sale hour applies only to later marks.
    assert check(*fixture()) == {"checked": 4, "unique": 4}
    for event in (0, 1, 4, 12, 24):
        assert check(*fixture(event, TOUCH)) == {"checked": 4, "unique": 4}
    for event in (1, 3, 4, 12, 24):
        assert check(*fixture(event, GAP)) == {"checked": 4, "unique": 4}
    cases, tape = fixture(1, TOUCH, repeated=True)
    # Once stopped, missing later bars cannot create a second sale.
    del tape[entry+2]
    assert check(cases, tape) == {"checked": 8, "unique": 4}
    cases["restart", "kucoin", "200"][0]["marks"][4]["credit"] = "0.51"
    reject(cases, tape)
    for field in ("credit", "net", "sell", "gross", "reason", "exit"):
        cases, tape = fixture(4, TOUCH)
        cases["full", "kucoin", "200"][0]["marks"][4][field] = "0.001"
        reject(cases, tape)
    for field in ("units", "debit", "buy", "settled", "gross"):
        cases, tape = fixture()
        cases["full", "kucoin", "200"][0][field] = "0.01"
        reject(cases, tape)
    for t in (entry+2, entry+24):
        for bad in (None, (F(100), F(100), F(110), F(100))):
            cases, tape = fixture()
            tape[t] = bad
            reject(cases, tape, lib["Withheld"])
    print("12 valid tapes, 12 rejected field changes, 4 malformed or missing bars with debit preserved")


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3,12) and sys.dont_write_bytecode
    assert sys.flags.isolated and sys.flags.no_site
    test()
