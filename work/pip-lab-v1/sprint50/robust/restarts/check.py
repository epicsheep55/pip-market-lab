"""Integer day-by-day counterpart and synthetic failed-sale challenge. Read only."""
import csv
import json
import runpy
import sys
from datetime import date, timedelta
from decimal import Decimal as D, localcontext
from pathlib import Path

HERE = Path(__file__).resolve().parent
UNIT = 10**8
USD = UNIT*UNIT*1000
ONE = timedelta(days=1)
TRIO = ("BNB", "BTC", "ETH")


def exact(x):
    assert int(x*UNIT) == x*UNIT
    return int(x*UNIT)


def show(amount, scale=USD):
    return format(D(amount)/scale, ".12f")


def integer_replay(row, tape, limits, skip=None):
    d = date.fromisoformat(row["start"]+"-01")
    stop = date.fromisoformat(row["end"]+"-01")
    months = int(row["months"])
    fee = {"Base":2, "Stress":5}[row["cost"]]
    repeated = row["method"]=="Fixed"
    capital = last = peak = balance = 40000*USD
    total_fee = sales = num = 0
    den = 1
    pnl = dict.fromkeys(TRIO, 0)
    open_lots = {}
    changes = []
    while d <= stop or d.month == stop.month and d.year == stop.year:
        end = (d+ONE).day == 1
        if d.day == 2 and (repeated or not changes):
            # 10% rounded down to whole cents before any debit.
            max_cents = (balance*10)//USD
            allowed = max_cents*(USD//100)
            for c in TRIO:
                if c == skip:
                    continue
                px = tape[c][d][0]
                lot = limits[c][0]
                lots = allowed//(px*lot*(1000+fee))
                q = lots*lot
                assert q*100 <= tape[c][d-ONE][2] and q % lot == 0
                assert q*px >= limits[c][3]*UNIT and limits[c][1]<=q<=limits[c][2]
                debit = px*q*(1000+fee)
                assert 0 < debit <= allowed <= balance
                balance -= debit
                total_fee += fee*px*q
                open_lots[c] = q
                pnl[c] -= debit
        mark = balance
        for c, units in open_lots.items():
            px = tape[c][d][1]
            credit = units*px*(1000-fee)
            mark += credit
            if end and (repeated or d>=stop):
                assert units*100 <= tape[c][d-ONE][2] and units*px >= limits[c][3]*UNIT
                balance += credit
                total_fee += fee*px*units
                sales += 1
                pnl[c] += credit
        if end:
            if repeated or d>=stop:
                assert mark == balance
                open_lots.clear()
            changes.append(mark-last)
            last = mark
        peak = max(peak,mark)
        if (peak-mark)*den > peak*num:
            num, den = peak-mark, peak
        d += ONE
    assert not open_lots and len(changes)==months and sum(changes)==balance-capital==sum(pnl.values())
    target = capital + months*4000*USD
    if skip:
        assert row["omit_end_usd"] == show(balance)
        assert int(row["omit_passes"]) == (balance>=target)
        return
    assert row["status"]=="settled" and row["reason"]=="" and int(row["sales"])==sales
    assert row["refused"]=="0" and row["end_usd"]==show(balance) and row["fees_usd"]==show(total_fee)
    assert row["drawdown_pct"]==show(num*100, den)
    assert int(row["passes"]) == (balance>=target)
    assert int(row["every_month"]) == (min(changes)>=4000*USD)
    if balance>=target:
        assert row["omitted"] == sorted(pnl, key=lambda c: (-pnl[c], c))[0]
        assert row["less_best_gain_usd"] == show(sum(changes)-max(changes))
        assert int(row["less_best_passes"]) == (balance-max(changes)>=target)
        integer_replay(row,tape,limits,row["omitted"])
    else:
        assert row["omitted"] == row["less_best_gain_usd"] == row["omit_end_usd"] == ""


def verify():
    # Reuse only the pinned archive parser for this second arithmetic implementation.
    calc = runpy.run_path(str(HERE/"reconstruct.py"))
    bars, rules = calc["load"]()
    tape = {c:{d:tuple(map(exact,r)) for d,r in zip(calc["DAYS"],bars[c],strict=True)} for c in TRIO}
    limits = {c:tuple(map(exact,rules[c])) for c in TRIO}
    with (HERE/"Cases.csv").open(encoding="ascii",newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 560
    for row in rows:
        integer_replay(row,tape,limits)
    report = json.loads((HERE/"Summary.json").read_bytes())
    joint_dates = []
    for group in report["components"]:
        subset = [r for r in rows if r["method"]==group["method"] and int(r["months"])==group["months"]]
        joint = {r["start"] for r in subset if r["passes"]=="1" and r["cost"]=="Base"} & {
                 r["start"] for r in subset if r["passes"]=="1" and r["cost"]=="Stress"}
        assert sorted(joint)==group["joint_starts"]
        # Exhaustively check pairwise interval intersection. This proves a maximum of one.
        winners = [r for r in subset if r["start"] in joint]
        joint_dates.extend((r["start"],r["end"]) for r in winners if r["cost"]=="Base")
        assert winners and max(r["start"] for r in winners) <= min(r["end"] for r in winners)
        assert len(group["disjoint_bound"]) == 1
    assert len(joint_dates)==26 and max(a for a,b in joint_dates)=="2021-01" and min(b for a,b in joint_dates)=="2021-02"
    assert [r["omitted"] for r in rows if r["passes"]=="1"]==["BNB"]*54
    assert not any(int(r["every_month"]) for r in rows)
    for rule, expected in [("Fixed",set()), ("Hold", {f"2020-{m:02d}" for m in range(3,13)})]:
        eligible = {r["start"] for r in rows if r["method"]==rule and r["months"]=="16"}
        assert len(eligible)==68
        both=set()
        for start in eligible:
            same = [r for r in rows if r["method"]==rule and r["start"]==start]
            assert {(r["months"],r["cost"]) for r in same}=={(m,c) for m in ("12","16") for c in ("Base","Stress")}
            if all(r["passes"]=="1" for r in same):
                both.add(start)
        assert both == expected
        print(rule, "both horizons and both fees",len(both),"/",len(eligible))
    # Isolate a blocked terminal sale and a refused buy by mutating only the in-memory prior volume.
    for d, side in [(date(2020,12,30),"exit"), (date(2020,1,1),"entry")]:
        j = calc["DAYS"].index(d)
        old = bars["BNB"][j]
        bars["BNB"][j] = (*old[:2],D("0.00000001"))
        for method in ("Fixed", "Hold"):
            result = calc["simulate"](bars,rules,method,0,12,D(".002"))
            if side=="exit":
                assert result["status"]=="withheld" and not result["passes"] and "end_usd" not in result
                assert result["reason"]=="BNB 2020-12-31 volume"
            else:
                assert result["status"]=="settled" and result["refused"]==1
        bars["BNB"][j] = old
    print("560 integer reviews, 54 omission replays, 26 matched hits overlapping Jan-Feb 2021, two blocked exits and two refused buys verified.")


if __name__ == "__main__":
    if sys.version_info[:2]!=(3,12) or not __debug__:
        raise RuntimeError("Python 3.12 with assertions required")
    with localcontext() as ctx:
        ctx.prec = 50
        verify()
