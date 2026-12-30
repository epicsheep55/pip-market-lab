"""Synthetic boundary cases. Never import, run or contact the quote collector."""
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path
import json
import runpy

HERE = Path(__file__).resolve().parent
PULSE = HERE.parents[3]
NS = 1_000_000_000
DAY = 86_400*NS
OPEN, CLOSE = 52_200*NS, 75_600*NS
FLOOR = 62_040*NS
BASE, GAP = 64_800*NS, 900*NS
FLAGS = ("descriptive", "supported", "tighter")
STOCKS = "AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split()


def stamp(t):
    day,part = divmod(t,DAY)
    minutes,nanos = divmod(part,60*NS)
    hour,minute = divmod(minutes,60)
    second,fraction = divmod(nanos,NS)
    d = date(2026,12,30)+timedelta(days=day)
    return f"{d}T{hour:02d}:{minute:02d}:{second:02d}.{fraction:09d}Z"


def scenarios():
    # name, expected tiers, changed observations. An omitted change uses the baseline.
    yield "exact_900", "111", {}
    yield "utc_only", "100", dict(mono=None)
    yield "one_monotonic_missing", "100", dict(mono="one")
    yield "pre_registration", "000", dict(start=15*3600*NS)
    yield "registration_equality", "000", dict(start=FLOOR)
    yield "source_equals_floor", "000", dict(start=FLOOR+1,age1=1)
    yield "after_floor_by_ns", "111", dict(start=FLOOR+1)
    yield "open_dec31", "111", dict(start=DAY+OPEN)
    yield "before_open_dec31", "000", dict(start=DAY+OPEN-1)
    yield "source_before_open", "000", dict(start=DAY+OPEN,age1=1)
    yield "last_valid_ns", "111", dict(start=DAY+CLOSE-GAP-1)
    yield "close_equality", "000", dict(start=DAY+CLOSE-GAP)
    yield "receipt_at_close", "000", dict(start=DAY+CLOSE-GAP-1,gap=GAP+1,age2=1)
    yield "overnight", "000", dict(gap=DAY)
    yield "next_year", "000", dict(start=2*DAY+OPEN)
    yield "same_day_long_gap", "111", dict(start=DAY+OPEN,gap=CLOSE-OPEN-1)
    yield "age_10s", "111", dict(age1=10*NS,age2=10*NS)
    yield "age_10s_plus_ns", "110", dict(age1=10*NS+1,age2=10*NS+1)
    yield "age_30s", "110", dict(age1=30*NS,age2=30*NS)
    yield "first_age_30s_plus_ns", "000", dict(age1=30*NS+1)
    yield "second_age_30s_plus_ns", "000", dict(age2=30*NS+1,gap=960*NS)
    yield "reader_ceiling_90s", "000", dict(age1=90*NS,age2=90*NS)
    yield "future_by_ns", "000", dict(age2=-1)
    yield "source_gap_short_by_ns", "000", dict(age2=1)
    yield "receipt_gap_short_by_ns", "000", dict(age1=1,gap=GAP-1,mono=GAP)
    yield "duplicate_receipts", "000", dict(gap=0)
    yield "duplicate_source", "000", dict(gap=NS,age2=NS)
    yield "reversed_receipts", "000", dict(gap=-GAP)
    yield "same_monotonic", "100", dict(mono=0)
    yield "short_monotonic", "100", dict(mono=GAP-1)
    yield "drift_ahead_1s", "111", dict(mono=GAP+NS)
    yield "drift_behind_1s", "111", dict(gap=GAP+NS,mono=GAP)
    yield "drift_ahead_1s_plus_ns", "100", dict(mono=GAP+NS+1)
    yield "drift_behind_1s_plus_ns", "100", dict(gap=GAP+NS+1,mono=GAP)
    yield "inconsistent_age_ms", "000", dict(wrong_ms=True)


def cases():
    make = runpy.run_path(str(HERE/"fixture.py"))["fixture"]
    for name,tier,params in scenarios():
        one,two = make()
        start, gap = params.get("start",BASE), params.get("gap",GAP)
        a, b = params.get("age1",0),params.get("age2",0)
        mono = params.get("mono",gap)
        for r,t,age in ((one,start,a),(two,start+gap,b)):
            r["observed_utc"] = stamp(t)
            r["rows"][0].update(source_utc=stamp(t-age),age_ms=age//1_000_000)
        if mono is not None:
            one["monotonic_ns"] = 2*DAY
            if mono != "one":
                two["monotonic_ns"] = 2*DAY + mono
        if params.get("wrong_ms"):
            two["rows"][0]["age_ms"] = 1
        yield name, one, two, tuple(x=="1" for x in tier), gap, gap+a-b, [a,b]


def check():
    if not __debug__:
        raise RuntimeError("Requires assertions")
    for path,pin in [
        (HERE/"fixture.py","b15bc4faff5aa3b79c57705804d6fc169e5e5546f539c2cded397979864def1c"),
        (HERE.parent/"Plan.md","9bfdbb4b254036adf8bd5bf8c29107f2533526534e43f5e1a9e9b447178b6605"),
        (PULSE/"operator/iex.py","5b1a83c7ac9fa479721a15abebe23433fefb5cfaea9f162ae90bbcf9b05e99f6"),
        (PULSE/"opportunity/funds/session.py","ee26e608ac56f58fb8c47b31dcd4e4d819c43f71f3357af4057c7f9360f5a03d")]:
        assert sha256(path.read_bytes()).hexdigest() == pin, path.name
    one,two = runpy.run_path(str(HERE/"fixture.py"))["fixture"]()
    assert stamp(FLOOR)=="2026-12-30T17:14:00.000000000Z"
    assert stamp(OPEN)[11:19]=="14:30:00" and stamp(CLOSE)[11:19]=="21:00:00"
    for r,t in ((one,BASE),(two,BASE+GAP)):
        assert set(r)==set("research_only orders source observed_utc requested received recent rows".split())
        assert r["research_only"] is True and type(r["orders"]) is int and not r["orders"]
        assert r["source"]=="Alpaca IEX only" and (r["requested"],r["received"],r["recent"])==(21,1,1)
        assert r["observed_utc"]==r["rows"][0]["source_utc"]==stamp(t)
        syms = [q["symbol"] for q in r["rows"]]
        assert len(syms)==len(set(syms))==21 and syms==sorted(syms)
        assert [q["symbol"] for q in r["rows"] if q["primary"]=="XNAS"]==STOCKS
        assert [(q["symbol"],q["primary"]) for q in r["rows"] if q["primary"]!="XNAS"]==[
            ("SPY","ARCX"),("TEVA","XNYS"),("VNQ","ARCX")]
        assert all(q["eligible"] is False and q["venue"]=="IEX" for q in r["rows"])
        assert r["rows"][0]["status"]=="recent IEX" and all(q["status"]=="missing" for q in r["rows"][1:])
    expected = {name:bits for name,bits,_ in scenarios()}
    assert len(expected)==len(list(cases()))
    # Second check on the independent, hand-declared expected statuses.
    for name,a,b,flags,rgap,sgap,ages in cases():
        times = [r[k] for pair in (a,b) for r,k in [
            (pair,"observed_utc"),(pair["rows"][0],"source_utc")]]
        days = {t[:10] for t in times}
        in_session = len(days)==1 and days<={"2026-12-30","2026-12-31"} and all(
            t > "2026-12-30T17:14:00.000000000Z" and "14:30:00" <= t[11:19] < "21:00:00" for t in times)
        consistent = all(r["rows"][0]["age_ms"]==age//1_000_000 for r,age in zip((a,b),ages))
        ordinary = in_session and consistent and min(rgap,sgap)>=GAP and min(ages)>=0 and max(ages)<=30*NS
        witnessed = False
        if ordinary and "monotonic_ns" in a and "monotonic_ns" in b:
            mgap = b["monotonic_ns"]-a["monotonic_ns"]
            witnessed = mgap >= GAP and abs(mgap-rgap)<=NS
        assert (ordinary,witnessed,witnessed and max(ages)<=10*NS)==flags, name
    return expected


def audit(analyze):
    """Check the independent expected matrix against a supplied offline evaluator."""
    expected = check()
    for name,a,b,flags,rgap,sgap,ages in cases():
        result = analyze(a,b)
        assert len(result["rows"])==result["summary"]["requested"]==18, name
        assert sorted(r["symbol"] for r in result["rows"])==STOCKS, name
        stock, = [r for r in result["rows"] if r["symbol"]=="AAPL"]
        assert all(stock[k] is v for k,v in zip(FLAGS,flags)), (name, flags, stock)
        assert all(not r[k] for r in result["rows"] if r["symbol"]!="AAPL" for k in FLAGS), name
        if flags[0] or name in ("duplicate_source","duplicate_receipts","source_gap_short_by_ns","receipt_gap_short_by_ns"):
            assert result["receipt_gap_ns"]==rgap and stock["source_gap_ns"]==sgap, name
            assert stock["age_ns"]==ages, name
    return dict(cases=len(expected),**{k:sum(v[i]=="1" for v in expected.values()) for i,k in enumerate(FLAGS)})


if __name__=="__main__":
    print(json.dumps(check(),indent=2))
