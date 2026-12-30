"""Independent adverse candles for PIP-168. All raw quotes here are synthetic."""
import csv
import hashlib
import json
from datetime import date, timedelta
from fractions import Fraction as Q
from math import ceil
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parent
PRINCIPAL = 620000
CAPITAL = 8000000
COSTS = {"standard": (Q(499, 500), 6200), "stress": (Q(199, 200), 12400)}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ledger(entry, price, case):
    retain, fixed = COSTS[case]
    raw = PRINCIPAL * Q(str(price)) / Q(str(entry))
    after = int(raw * retain * retain)
    return {"net": after - PRINCIPAL - fixed, "cost": int(raw) - after + fixed,
            "gross_sale": int(raw), "after_rate": after, "fixed_both": fixed}


def quote(net, case="standard", entry=10000):
    # Smallest whole-cent quote crossing a desired floored net dollar threshold.
    retain, fixed = COSTS[case]
    cents = ceil((net + PRINCIPAL + fixed) * entry * 100 / (PRINCIPAL * retain ** 2))
    px = Q(cents, 100)
    assert ledger(entry, px, case)["net"] == net
    return px


def scenario(name, bars, day, price, reason, rule="half", case="standard",
             delay=1, first="2024-01-01", last_pre_close=10001):
    # Each input bar is open, close, optional high, optional low.
    start = date.fromisoformat(first)
    back = [(10000, 10000)] * 60 + [(10000, last_pre_close)]
    rows = []
    for n, bar in enumerate(back + bars):
        d = start + timedelta(days=n-61)
        op, cl, *rest = bar
        high = rest[0] if rest else max(op, cl)
        low = rest[1] if len(rest) > 1 else min(op, cl)
        assert 0 < low <= min(op, cl) <= max(op, cl) <= high
        rows.append([str(d), *map(str, [op, high, low, cl])])
    return {"name": name, "case": case, "rule": rule, "delay": delay, "first": first,
            "warmup_last": rows[60], "bars": rows[61:], "exit_date": rows[61+day][0],
            "price": str(price), "reason": reason, "net": ledger(bars[0][0],price,case)["net"]}


def fixtures():
    tests = []
    a = tests.append
    for case in COSTS:
        for rule, cut in (("half",31000),("three_quarters",46500)):
            # A close one microdollar over the exact trigger cannot exercise the rule.
            # A much higher intraday high would incorrectly change that decision.
            for peak in (62000, 62001):
                bars = [(10000, quote(peak, case), 15000), (11200, quote(cut+1,case)),
                        (10600, quote(cut,case)), (10050,13500,14000,8400), (13000,13000)]
                a(scenario(f"integer_edge_{case}_{rule}_{peak}", bars, 3, 10050,
                           "protect", rule, case))
            bars = [(10000,quote(61999,case),18000), (11000,quote(cut,case)),
                    (10800,10700),(8000,10200)]
            a(scenario(f"below_arm_{case}_{rule}",bars,3,8000,"gap",rule,case))
    peak = (10000,quote(62000))
    drop = (11000,quote(31000))
    a(scenario("stress_ignores_standard_arm", [peak,drop,(11000,11000),(8000,10000)],
               3,8000,"gap",case="stress"))
    a(scenario("gap_beats_pending", [peak,drop,(8100,12000),(12300,12500)],2,8100,"gap"))
    a(scenario("delay_remains_after_recovery", [peak,drop,(11000,13000),(12000,14000)],
               3,12000,"protect",delay=2))
    a(scenario("delay_canceled_by_stop", [peak,drop,(9400,13000,14000,8400),(12000,14000)],
               2,8500,"stop",delay=2))
    a(scenario("forced_last_close", [peak,drop],1,quote(31000),"end"))
    a(scenario("year_boundary", [peak,drop,(9000,13000)],2,9000,"protect",first="2024-12-31"))
    a(scenario("base_stop_same_day", [(10000,13500,16000,8500),(15000,14000)],
               0,8500,"stop"))
    a(scenario("base_ignores_profit", [peak,drop,(10300,13000,14000,8400)],2,8500,"stop","sma"))
    a(scenario("passive_ignores_profit_and_stop", [peak,drop,(8000,13000,14000,7500)],
               2,13000,"end","hold"))
    # At entry the short average has just crossed up. Two closes then force
    # a decline below the long average on the same open as a queued profit sale.
    falling = [(9000,quote(62000,entry=9000)), (9900,quote(31000,entry=9000))]
    for px, reason in ((8050,"cross"),(7500,"gap"),(7650,"stop")):
        a(scenario(f"falling_cross_pending_{px}",falling+[(px,13000,14000,7100)],2,px,reason))
    a(scenario("today_close_cannot_buy_today",
               [(10000,10001), (10000,12000,15000,8500), (15000,15000)],
               1,8500,"stop",last_pre_close=10000))
    return tests


def serialize(scenarios):
    return json.dumps({"units": "prices as exact USDT fractions, net gains in microdollars",
                       "warmup": "60 flat 10000 days and warmup_last",
                       "bar_order": ["date","open","high","low","close"],
                       "tests": scenarios},indent=2) + "\n"


if __name__ == "__main__":
    result = serialize(fixtures())
    path = HERE/"Fixtures.json"
    if path.exists():
        assert path.read_text(encoding="utf-8") == result
    else:
        path.write_text(result,encoding="utf-8",newline="\n")
    print(len(fixtures()),"scenarios",digest(path))
