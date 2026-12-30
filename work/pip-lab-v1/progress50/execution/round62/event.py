"""PIP-434. Reconstruct one nominated historical event. No writes or scenario search."""
import csv
from datetime import datetime, UTC
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from struct import Struct

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
SRC = LAB/"progress50/ideas/round59"
DECISION = int(datetime(2025,10,8,18,tzinfo=UTC).timestamp())
HOUR = 3600
FEEDS = ("kucoin","binance")
UP, DOWN = D("1.001"), D(".999")


def checked(path, pin):
    raw = path.read_bytes()
    assert path == path.resolve() and sha256(raw).hexdigest() == pin
    return raw


def records(raw):
    return csv.DictReader(StringIO(raw.decode("utf8")))


def at(i):
    return datetime.fromtimestamp(DECISION+i*HOUR,UTC).strftime("%Y-%m-%dT%H:%MZ")


def sources():
    release = json.loads(checked(SRC/"Release.json","09f63cce64821517ecc59f7d1270107cc8d2c279e23c6274203647d68d0feed3"))
    files = release["files"]
    assert files["Freeze.json"] == "94c1c3eed556b812f1ddedcb4844b971f152ab6e67535d2bc685c36729a73167"
    frozen = json.loads(checked(SRC/"Freeze.json",files["Freeze.json"]))
    assert files["Plan.md"] == frozen["plan"] and files["Sales.csv"] == (
        "09368bb6daf5d03ebb0f779c7e8d3ee480077dc820f68fd3faca53bb04d3c19f")
    def source(name):
        return checked(LAB/name,frozen["inputs"][name])
    rules = json.loads(source("teams/quantity_hold/Rules.json"))["ZEC"]
    rules = {k:D(v) for k,v in rules.items()}
    assert rules["tick"] == D(".001") and rules["step"] == D(".0001")
    sales = {}
    for r in records(checked(SRC/"Sales.csv",files["Sales.csv"])):
        if (r["decision"],r["symbol"],r["window"]) != (at(0),"ZEC","full"):
            continue
        key = r["feed"], int(r["micro"])
        assert key not in sales and D(r["cap"]) == D(".62") and r["entry"] == at(1)
        sales[key] = r
    assert set(sales) == {(f,m) for f in FEEDS for m in (0,200)}
    source("progress50/ideas/round51/breadth/reconstruct.py")  # Pinned rule definition only.
    meta = json.loads(source("inputs/majors.json"))
    tape = source("inputs/majors.bin")
    stride = Struct("<7d")
    assert len(tape) == len(meta["symbols"])*meta["hours"]*stride.size
    assert meta["end"]-meta["start"] == meta["hours"]*HOUR and meta["bar"].startswith("open high low close ")
    assert meta["start"]%HOUR == 0 and meta["sha"] == sha256(tape).hexdigest()
    streams = {f:{} for f in FEEDS}
    for n, pair in enumerate(meta["symbols"]):
        coin = pair.removesuffix("USDT")
        assert coin not in streams["kucoin"] and pair == coin+"USDT"
        # Only the preceding hours for the nomination. After D, only the named asset.
        window = range(-168,74 if coin=="ZEC" else 0)
        a, b = {}, {}
        for r in records(source("venue_public/"+coin+".csv")):
            i,extra = divmod(int(r["epoch"])-DECISION,HOUR)
            if i in window:
                assert extra == 0 and i not in a
                a[i] = tuple(D(r[field]) for field in ("open","low","close"))
        for i in window:
            k = (DECISION - meta["start"])//HOUR + i
            assert 0 <= k < meta["hours"]
            row = stride.unpack_from(tape,(n*meta["hours"]+k)*stride.size)
            b[i] = tuple(D(str(row[c])) for c in (0,2,3))
        for f, data in zip(FEEDS,(a,b),strict=True):
            assert list(data) == list(window)
            for opening,low,close in data.values():
                assert all(q.is_finite() and q>0 for q in (opening,low,close)) and low<=min(opening,close)
            streams[f][coin] = data
    assert all(len(book)==7 for book in streams.values())

    # Verify archived O/L/C on both independent execution extracts for the single event.
    expected = {at(i):i for i in range(-1,74)}
    for name in ("recovery/Hours.csv","critic/Hours.csv"):
        assert frozen["local"][name] == files[name]
        seen = {f:[] for f in FEEDS}
        for r in records(checked(SRC/name,files[name])):
            if r["symbol"] != "ZEC" or r["hour"] not in expected:
                continue
            f, i = r["feed"], expected[r["hour"]]
            seen[f].append(i)
            assert tuple(D(r[k]) for k in ("open","low","close")) == streams[f]["ZEC"][i]
        assert all(h == list(range(-1,74)) for h in seen.values())
    return rules, sales, streams


def nomination(book):
    # D-25 through D-1 inclusive yield 24 completed hourly changes.
    rises = sum(x[-1][2]>x[-25][2] for x in book.values())
    weak = [i for i in range(-24,0) if sum(x[i][2]<x[i-1][2] for x in book.values()) >= 4]
    score = {coin:sum(series[i][2]>series[i-1][2] for i in weak) for coin,series in book.items()}
    runner = max(v for k,v in score.items() if k!="ZEC")
    assert rises>=4 and score["ZEC"]>runner
    return dict(complete_hours_per_coin=168, symbols=len(book), positive_day=rises,
                weak_hours=len(weak), winner="ZEC", winner_points=score["ZEC"], next_best=runner)


def reconstruct():
    rule, sales, books = sources()
    tick, step = rule["tick"],rule["step"]
    pick = {f:nomination(books[f]) for f in FEEDS}
    assert all([q[k] for k in ("positive_day","weak_hours","winner_points","next_best")]==[7,12,8,3] for q in pick.values())
    def adjusted(price, purchase=False):
        factor, side = (UP, ROUND_CEILING) if purchase else (DOWN, ROUND_FLOOR)
        return (price*factor/tick).to_integral_value(rounding=side)*tick
    def eligible(q,x):
        assert rule["minimum"]<=q<=rule["maximum"] and q%step==0
        assert max(rule["quote_min"],rule["min_funds"]) <= q*x <= rule["quote_max"]
    def size(x,cap,fee):
        q = ((cap-fee)/(x*UP*step)).to_integral_value(rounding=ROUND_FLOOR)*step
        assert q*x>=D(".42") and x*q*UP+fee <= cap < x*(q+step)*UP+fee
        eligible(q,x)
        eligible(q,adjusted(x*D(".85")))
        return q
    records_out, ledger, facts = [], {}, {}
    for f in FEEDS:
        bars = books[f]["ZEC"]
        opening, close = bars[1][0], bars[-1][2]
        buy = adjusted(opening,True)
        stop = buy*D(".85")
        held = {}
        for i in range(1,74):
            op = bars[i][0]
            if i==73:
                held[i] = ((op-stop)/tick,None,"time")
                raw, why = op,"time"
                break
            low = bars[i][1]
            held[i] = ((op-stop)/tick,(low-stop)/tick,"stop" if low<=stop else "hold")
            if low<=stop:
                raw, why = min(op,stop),"stop"
                break
        ledger[f] = held
        sell = adjusted(raw)
        edge = min((k for k,v in held.items() if v[1] is not None), key=lambda k:held[k][1])
        facts[f] = dict(previous_close=close,entry_open=opening,adjusted_buy=buy,trigger=stop,
                        lows_tested=sum(x[1] is not None for x in held.values()),closest_at=at(edge),
                        exit_utc=at(i),reason=why,raw_exit=raw,adjusted_sale=sell)
        for micro in (0,200):
            stored = sales[(f,micro)]
            fee, cap = D(micro)/1_000_000, D(stored["cap"])
            prior = size(adjusted(close,True),cap,fee)
            q = size(buy,cap,fee)
            for h,(_,_,action) in held.items():
                if action=="hold":
                    eligible(q,adjusted(bars[h][2]))
            eligible(q,sell)
            debit, credit = buy*q*UP+fee, sell*q*DOWN-fee
            amounts = dict(units=q,buy=buy,sell=sell,debit=debit,credit=credit,net=credit-debit,gross=q*(raw-opening))
            assert all(D(stored[k])==v for k,v in amounts.items())
            assert stored["reason"]==why and stored["exit"]==at(i)
            records_out.append(dict(feed=f,extra_micro_per_side=micro,prior_gate_units=prior,
                                    entry_utc=at(1),exit_utc=at(i),reason=why,trigger=stop,raw_exit=raw,**amounts))
    shared = sorted(set(ledger["kucoin"]) & set(ledger["binance"]))
    first = next(h for h in shared if ledger["kucoin"][h][2] != ledger["binance"][h][2])
    assert first==51 and all(ledger[f][h][2]=="hold" for f in FEEDS for h in range(1,first))
    bars_out = []
    for h in range(1,74):
        item = dict(hour_utc=at(h),hours_from_entry=h-1)
        for f in FEEDS:
            om,lm,action = ledger[f].get(h,(None,None,"closed"))
            item[f+"_open_minus_stop_ticks"] = om
            item[f+"_low_minus_stop_ticks"] = lm
            item[f+"_action"] = action
        bars_out.append(item)
    for f in FEEDS:
        op,low,_ = books[f]["ZEC"][first]
        om,lm,action = ledger[f][first]
        assert om>0
        facts[f]["divergence"] = dict(open=op,low=low,open_margin_ticks=om,low_margin_ticks=lm,action=action)
        for r in records_out:
            if r["feed"]==f:
                r.update(decisive_hour=at(first),decisive_open=op,decisive_low=low,low_minus_stop_ticks=lm)
    assert ledger["kucoin"][first][1]==D("6586.55") and ledger["binance"][first][1]==D("-2829.45")
    assert facts["kucoin"]["previous_close"] != facts["binance"]["previous_close"]
    assert facts["kucoin"]["entry_open"] != facts["binance"]["entry_open"]
    summary = dict(task="PIP-434",decision=at(0),nomination=pick,tick=tick,step=step,feeds=facts,
                   earliest_sizing_price_difference=at(-1),first_held_bar_price_difference=at(1),
                   first_stop_verdict_difference=at(first),prior_common_hold_hours=first-1,
                   matching_source_feed_hours=150,prices_per_extract=450,matched_sales=len(records_out),
                   verified_fills=0,new_market_observations=0,live_authority=False,official_credit=0)
    return summary, records_out, bars_out
