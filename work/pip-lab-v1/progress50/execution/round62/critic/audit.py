"""PIP-434. Independent exact audit of one archived nomination, no engine imports."""
from datetime import datetime, timezone
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
import csv
import io
import json
import math
import struct


LAB = Path(__file__).resolve().parents[4]
STUDY = LAB / "progress50/ideas/round59"
PINS = {
    "Plan.md": "7bc43ebe0ec380c7698dbd65c1b893549b036ebce1e3bb77609fa4819e6a8a89",
    "Sales.csv": "09368bb6daf5d03ebb0f779c7e8d3ee480077dc820f68fd3faca53bb04d3c19f",
    "Freeze.json": "94c1c3eed556b812f1ddedcb4844b971f152ab6e67535d2bc685c36729a73167",
    "Release.json": "09f63cce64821517ecc59f7d1270107cc8d2c279e23c6274203647d68d0feed3",
}
D = int(datetime(2025, 10, 8, 18, tzinfo=timezone.utc).timestamp())
H, SCALE = 3600, 10**10


def stamp(h):
    return datetime.fromtimestamp(D + h*H, timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def read(path, pin):
    b = path.read_bytes()
    assert sha256(b).hexdigest() == pin
    return b


def integer(value, scale):
    v = F(str(value))*scale
    assert v.denominator == 1
    return v.numerator


def exact(n, places):
    q, r = divmod(abs(n), 10**places)
    return ("-" if n < 0 else "") + f"{q}.{r:0{places}d}"


def ohlc(values, h):
    if h == 73:  # The scheduled sale uses only the open.
        price = integer(values[0],1000)
        assert price > 0
        return price, None, None
    op, high, low, close = (integer(v,1000) for v in values)
    assert 0 < low <= min(op,close) <= max(op,close) <= high
    return op, low, close


def hours(feeds, sales):
    def get(name):
        return read(LAB / name, feeds[name])

    manifest = json.loads(get("venue_public/Manifest.json"))
    assert not manifest["stopped"] and manifest["missing"]["ZEC"] == 0
    assert manifest["files"]["ZEC.csv"] == feeds["venue_public/ZEC.csv"]
    expected = {}
    for venue in ("kucoin", "binance"):
        last, = {r["exit"] for r in sales if r["feed"] == venue}
        last_h, = [h for h in range(1,74) if stamp(h) == last]
        expected[venue] = [-1, *range(1,last_h+1)]
    ku, bn = {}, {}
    ku_reader = csv.reader(io.StringIO(get("venue_public/ZEC.csv").decode("ascii")), strict=True)
    assert next(ku_reader) == "epoch open high low close volume turnover".split()
    wanted = {D+h*H:h for h in expected["kucoin"]}
    for r in ku_reader:
        epoch = int(r[0])
        if epoch not in wanted:
            continue
        h = wanted[epoch]
        assert len(r) == 7 and h not in ku and all(F(x)>0 for x in r[5:])
        ku[h] = ohlc(r[1:5], h)
    assert list(ku) == expected["kucoin"]
    meta = json.loads(get("inputs/majors.json"))
    binary = get("inputs/majors.bin")
    layout = struct.Struct("<7d")
    assert meta["sha"] == feeds["inputs/majors.bin"]
    assert meta["bar"] == "open high low close quote count takerQuote"
    assert meta["symbols"].count("ZECUSDT") == 1
    count, start = meta["hours"], meta["start"]
    assert meta["end"] == start+count*H and len(binary) == count*len(meta["symbols"])*layout.size
    base = meta["symbols"].index("ZECUSDT")*count
    for h in expected["binance"]:
        offset, rem = divmod(D+h*H-start, H)
        assert rem == 0 and 0 <= offset < count and h not in bn
        r = layout.unpack_from(binary, (base+offset)*layout.size)
        assert all(map(math.isfinite,r)) and r[4]>0 and r[5].is_integer() and r[5]>0 and 0<=r[6]<=r[4]
        bn[h] = ohlc(r[:4], h)
    assert list(bn) == expected["binance"]
    return {"kucoin":ku, "binance":bn}


def trace(prices):
    # Prices in 0.001 ticks. Lows and unrounded triggers compared in 1/20 ticks.
    opening = prices[1][0]
    buy = (opening*1001+999)//1000
    threshold = 17*buy
    margins = {}
    for h in range(1,74):
        op, low, close = prices[h]
        if h == 73:
            reason, raw = "time", 20*op
            break
        margins[h] = 20*low-threshold
        if margins[h] <= 0:
            reason, raw = "stop", min(20*op, threshold)
            break
    assert h == max(prices)
    return dict(buy=buy, stop=threshold, exit=h, reason=reason, sale=raw, margins=margins)


def reconcile(r, bars, leg, rules):
    # Each quantity increment is 0.0001. Cash is in 1e-10 USDT units.
    q_min, q_max = (integer(rules[k],10000) for k in ("minimum","maximum"))
    p_min = max(integer(rules[k],SCALE) for k in ("min_funds","quote_min"))
    p_max = integer(rules["quote_max"],SCALE)
    x = int(r["micro"])*10000
    cap = integer(r["cap"], SCALE)
    cash_before = F(r["settled"])-F(r["net"])
    assert F(cap,SCALE) == min(F("0.62"),cash_before/10)

    def valid(q, price):
        return q_min <= q <= q_max and p_min <= q*price*1000 <= p_max

    def ticket(reference):
        px = (reference*1001+999)//1000
        lots = (cap-x)//(px*1001)
        debit = lots*px*1001+x
        assert debit <= cap < debit+px*1001
        assert lots*px*1000 >= 42*SCALE//100 and valid(lots,px)
        assert valid(lots,17*px*999//20000)
        return lots,px,debit

    prior = ticket(bars[-1][2])[0]
    q,buy,debit = ticket(bars[1][0])
    exit_h = leg["exit"]
    assert buy == leg["buy"] and r["entry"] == stamp(1)
    assert stamp(exit_h) == r["exit"] and r["reason"] == leg["reason"]
    for h in range(1,exit_h):
        assert valid(q, bars[h][2]*999//1000)
    sell = leg["sale"]*999//20000
    assert valid(q,sell)
    credit = q*sell*999-x
    gross = q*(leg["sale"]-20*bars[1][0])*50
    assert [q,buy,sell] == [integer(r["units"],10000), integer(r["buy"],1000), integer(r["sell"],1000)]
    assert [debit,credit,credit-debit,gross] == [integer(r[k],SCALE) for k in ("debit","credit","net","gross")]
    return {"fee_micro":int(r["micro"]), "prior_lots":prior, "entry_lots":q,
            "sell":exact(sell,3), "net":exact(credit-debit,10)}


def check():
    files = {k:read(STUDY/k,h) for k,h in PINS.items()}
    f, release = (json.loads(files[k]) for k in ("Freeze.json","Release.json"))
    assert all(release["files"][k] == PINS[k] for k in ("Freeze.json","Plan.md","Sales.csv"))
    assert f["study"] == "PIP-426" and f["plan"] == PINS["Plan.md"]
    assert release["entry_delay_hours"] == 1 and release["hold_hours"] == f["normal_hold_hours"] == 72
    assert f["extra_per_side"] == [0,200] and F(str(f["stop"])) == F(17,20)
    read(STUDY/"retest/primary.py",f["local"]["retest/primary.py"])
    read(LAB/"progress50/ideas/round51/recovery/archive.py",f["inputs"]["progress50/ideas/round51/recovery/archive.py"])
    rule = "teams/quantity_hold/Rules.json"
    zec = json.loads(read(LAB/rule, f["inputs"][rule]))["ZEC"]
    assert F(zec["tick"]) == F(1,1000) and F(zec["step"]) == F(1,10000)
    rows = [row for row in csv.DictReader(io.StringIO(files["Sales.csv"].decode("utf-8-sig")), strict=True)
            if row["window"] == "full" and row["decision"] == stamp(0) and row["symbol"] == "ZEC"]
    assert len(rows) == 4 and {(r["feed"],r["micro"]) for r in rows} == {
        (k,fee) for k in ("kucoin","binance") for fee in ("0","200")}
    bars = hours(f["inputs"],rows)
    legs = {key:trace(data) for key,data in bars.items()}
    k,b = legs["kucoin"],legs["binance"]
    assert bars["kucoin"][-1][2] - bars["binance"][-1][2] == -77
    common = sorted(k["margins"].keys() & b["margins"].keys())
    divergence = [h for h in common if (k["margins"][h] <= 0) != (b["margins"][h] <= 0)]
    assert divergence == [51] and common == list(range(1,52))
    h = divergence[0]
    low_delta = bars["kucoin"][h][1] - bars["binance"][h][1]
    trigger_delta = k["stop"] - b["stop"]
    margin_delta = k["margins"][h] - b["margins"][h]
    assert 20*low_delta - trigger_delta == margin_delta
    assert (low_delta,trigger_delta,margin_delta) == (9450,680,188320)
    result = {"decision":stamp(0), "first_price_difference":stamp(-1),
              "first_stop_difference":stamp(h), "prior_common_no_stop_hours":h-1,
              "kucoin_minus_binance":{"low":exact(low_delta,3), "threshold":exact(5*trigger_delta,5),
                                      "margin":exact(5*margin_delta,5), "margin_ticks":exact(5*margin_delta,2)}}
    for key,t in legs.items():
        data = bars[key]
        op,low,_ = data[h]
        assert op*20 > t["stop"]
        gap = t["margins"][h]
        result[key] = {"close_before":exact(data[-1][2],3), "entry_open":exact(data[1][0],3),
                       "buy":exact(t["buy"],3), "open":exact(op,3), "low":exact(low,3),
                       "stop":exact(5*t["stop"],5), "margin":exact(5*gap,5), "ticks":exact(5*gap,2),
                       "low_tests":len(t["margins"]), "exit":stamp(t["exit"]), "reason":t["reason"],
                       "sales":[reconcile(r,data,t,zec) for r in rows if r["feed"] == key]}
    return result


if __name__ == "__main__":
    assert __debug__
    print(json.dumps(check(), indent=2))
