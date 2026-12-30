"""PIP-434. Exact first-touch reconstruction of one Binance ZEC path."""
import csv
from datetime import datetime, timedelta
from fractions import Fraction as Q
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUN = HERE.parents[2] / "ideas/round59"
PIN = {
    "Plan.md": "7bc43ebe0ec380c7698dbd65c1b893549b036ebce1e3bb77609fa4819e6a8a89",
    "Freeze.json": "94c1c3eed556b812f1ddedcb4844b971f152ab6e67535d2bc685c36729a73167",
    "Release.json": "09f63cce64821517ecc59f7d1270107cc8d2c279e23c6274203647d68d0feed3",
    "Sales.csv": "09368bb6daf5d03ebb0f779c7e8d3ee480077dc820f68fd3faca53bb04d3c19f",
}
REVIEW = "2025-10-08T18:00Z"


def read(path, pin):
    assert path == path.resolve()
    data = path.read_bytes()
    assert sha256(data).hexdigest() == pin
    return data.decode("utf-8")


def exact(x):
    for places in range(20):
        n = x * 10**places
        if n.denominator == 1:
            whole, part = divmod(abs(n.numerator), 10**places)
            return ("-" if n < 0 else "") + str(whole) + (f".{part:0{places}d}" if places else "")
    raise ValueError("nonterminating result")


def stamp(offset):
    return (datetime.fromisoformat(REVIEW) + timedelta(hours=offset)).strftime("%Y-%m-%dT%H:%MZ")


def check():
    plan = read(RUN/"Plan.md", PIN["Plan.md"])
    assert "85% of adjusted purchase price" in plan and "D+73 opening" in plan
    freeze = json.loads(read(RUN/"Freeze.json", PIN["Freeze.json"]))
    release = json.loads(read(RUN/"Release.json", PIN["Release.json"]))
    assert release["freeze"] == PIN["Freeze.json"] and release["files"]["Sales.csv"] == PIN["Sales.csv"]
    assert release["hold_hours"] == 72 and release["entry_delay_hours"] == 1
    rules = "teams/quantity_hold/Rules.json"
    r = {k: Q(v) for k, v in json.loads(read(HERE.parents[3]/rules, freeze["inputs"][rules]))["ZEC"].items()}
    tick, step = r["tick"], r["step"]
    assert tick == Q("0.001") and step == Q("0.0001")
    sales = [row for row in csv.DictReader(StringIO(read(RUN/"Sales.csv", PIN["Sales.csv"])), strict=True)
             if (row["window"],row["feed"],row["decision"],row["symbol"]) == ("full","binance",REVIEW,"ZEC")]
    assert len(sales) == 2 and {row["micro"] for row in sales} == {"0","200"}
    assert all(row["entry"] == stamp(1) and row["reason"] == "stop" for row in sales)
    # Restrict reads to the pre-entry close and held hours through the reported exit.
    last, = {row["exit"] for row in sales}
    assert stamp(1) < last <= stamp(72)
    filename = "critic/Hours.csv"
    text = read(RUN/filename, release["files"][filename])
    labels = [stamp(-1)] + [stamp(h) for h in range(1, 73) if stamp(h) <= last]
    needed = frozenset(labels)
    rows = [line.split(",") for line in StringIO(text) if line.startswith("binance,ZEC,")
            and line.split(",",3)[2] in needed]
    assert [row[2] for row in rows] == labels
    bars = []
    for _, _, when, opening, low, close in rows:
        o, l, c = Q(opening), Q(low), Q(close.strip())
        assert 0 < l <= min(o,c)
        bars.append((when,o,l,c))
    up, down = Q(1001,1000), Q(999,1000)
    def buy(ref):
        return -((-ref*up)//tick)*tick
    def sell(ref):
        return (ref*down//tick)*tick
    preclose, opening = bars[0][3], bars[1][1]
    entry = buy(opening)
    stop = entry * Q(17,20)
    prior = []
    for when, o, low, _ in bars[1:]:
        distance = (low-stop)/tick
        if distance <= 0:
            break
        prior.append((distance,when,low))
    else:
        raise ValueError("no first touch through booked exit")
    assert when == last and len(prior) + 2 == len(bars)
    near, _, closest_low = min(prior)
    exit_price = sell(min(o,stop))
    matched = {}
    for row in sales:
        extra = Q(int(row["micro"]), 10**6)
        cap = Q(row["cap"])
        assert cap == Q("0.62")
        for ref in (preclose, opening):
            px = buy(ref)
            lot = ((cap-extra)//(up*px*step))*step
            assert r["minimum"] <= lot <= r["maximum"] and lot*px >= Q("0.42")
            assert lot*px*up+extra <= cap < (lot+step)*px*up+extra
            for price in (px, sell(px*Q(17,20)), exit_price):
                assert max(r["min_funds"],r["quote_min"]) <= lot*price <= r["quote_max"]
        debit, credit = lot*entry*up+extra, lot*exit_price*down-extra
        assert [Q(row[k]) for k in ("units","buy","sell","debit","credit","net","gross")] == [
            lot,entry,exit_price,debit,credit,credit-debit,lot*(min(o,stop)-opening)]
        matched[row["micro"]] = dict(units=exact(lot), net=exact(credit-debit))
    return dict(feed="binance", review=REVIEW, prior_close=exact(preclose),
                entry_time=stamp(1), entry_open=exact(opening), adjusted_buy=exact(entry),
                tick=exact(tick), stop=exact(stop), elapsed_hours=len(prior),
                hours_including_touch=len(prior)+1, prior_low=exact(closest_low),
                prior_nearest_hours=[t for d,t,_ in prior if d == near], prior_ticks=exact(near),
                first_touch=when, touch_open=exact(o), touch_low=exact(low),
                open_ticks=exact((o-stop)/tick), signed_ticks=exact(distance),
                opening_gap=o < stop, modeled_sale=exact(exit_price), matched=matched,
                actual_fill_verified=False)


if __name__ == "__main__":
    import sys
    assert __debug__ and sys.version_info[:2] == (3,12)
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    print(json.dumps(check(), sort_keys=True))
