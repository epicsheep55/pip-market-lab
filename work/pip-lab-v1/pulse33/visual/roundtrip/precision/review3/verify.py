"""Read-only rational reconstruction of the Apple history panel in Pulse review 3."""
from datetime import datetime
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
import json
import re

OP = Path(__file__).resolve().parents[4] / "operator"
SOURCE = OP / "paper/history"
REVIEW = "8b9da8da58643f6d162b6acae304ec1a4f2ed6d1a7c5a5c6e4b119e9ee17d34d"
RESULT = "a49a8a2b5425717b829bd73afc4bc848f4b0c70797106689d2b3347a0ff1c32d"


def read(path, checksum):
    b = path.read_bytes()
    assert sha256(b).hexdigest() == checksum, path.name
    return b.decode("utf8")


def fixed(number, places):
    scaled = round(abs(number) * 10**places)
    whole, remainder = divmod(scaled, 10**places)
    return ("-" if number < 0 else "") + f"{whole}.{remainder:0{places}d}"


def nanos(s):
    base, _, tail = s.removesuffix("Z").partition(".")
    return int(datetime.fromisoformat(base+"+00:00").timestamp()) * 10**9 + int(tail.ljust(9, "0"))


def inputs():
    result = json.loads(read(SOURCE / "Result.json", RESULT))
    history = json.loads(read(SOURCE / "History.json", result["source"]), parse_float=str)
    calendar = json.loads(read(SOURCE / "Calendar.json", history["calendar"]))
    read(SOURCE / "Plan.md", history["plan"])
    assert all(doc["research_only"] and doc["orders"] == 0 for doc in [calendar, history, result])
    assert result["feed"] == "SIP historical" and history["feed"] == "sip"
    assert result["symbol"] == history["symbol"] == "AAPL" and history["currency"] == "USD"
    sessions = calendar["sessions"]
    assert [s["date"] for s in sessions if s["close"] == "13:00"] == ["2026-11-27","2026-12-24"]
    dates = [s["date"] for s in sessions if s["open"] == "09:30" and s["close"] == "16:00"]
    assert dates == history["dates"] == sorted(set(dates)) == [p["day"] for p in result["pairs"]]
    assert len(sessions) == 22 and result["observations"] == len(dates) == 20
    assert dates[0] == result["start"] == "2026-11-30" and dates[-1] == result["last"] == "2026-12-29"
    assert history["requests"] == len(history["rows"]) == 40
    quotes = {(r["day"], r["slot"]):r for r in history["rows"]}
    assert len(quotes) == 40 and result["totals"] == {"pair":20}
    triples, mids = [], []
    for pair in result["pairs"]:
        day = pair["day"]
        assert pair["state"] == "pair"
        mid = {}
        for slot, clock in (("entry","17:38:10"), ("exit","17:53:10")):
            row = quotes[day,slot]
            q, prior = row["data"]
            target = nanos(day+"T"+clock+"Z")
            t = nanos(q["t"])
            assert row["status"] == "present" and target-5*10**9 <= nanos(prior["t"]) < t <= target
            assert q["z"] == "C" and q["c"] == ["R"] and q["ax"] and q["bx"]
            assert all(type(q[k]) is int and q[k] > 0 for k in ["as", "bs"])
            a,b = F(q["ap"]), F(q["bp"])
            spread = 20000*(a-b)/(a+b)
            assert 0 < b <= a and spread <= 25
            assert pair[slot] == dict(reason="pass", age_ns=target-t, time=q["t"],
                ask=str(q["ap"]), bid=str(q["bp"]), ask_size=q["as"], bid_size=q["bs"],
                buy_venue=q["ax"], sell_venue=q["bx"], spread_bps=fixed(spread,6))
            mid[slot] = (a+b)/2
        ask, bid = pair["entry"]["ask"], pair["exit"]["bid"]
        assert 1/F(ask) <= min(pair["entry"]["ask_size"],pair["exit"]["bid_size"])
        mids.append((mid["exit"]-mid["entry"])/F(ask))
        triples.append([day,ask,bid])
    return triples,sum(mids),result["comparisons"]


def model(triples, tick):
    """One tick equals 0.1 basis point, or 0.001% per side."""
    if type(tick) is not int or not 0 <= tick <= 200:
        raise ValueError("Expected an integer from 0 to 200")
    rate = F(tick,100000)
    net = {}
    for day, ask, bid in triples:
        proceeds = F(bid)/F(ask)
        net[day] = proceeds - 1 - rate*(1+proceeds)
    return net


def cents(x):
    return ("+" if x > 0 else "−" if x < 0 else "") + fixed(abs(x)*100,3) + "¢"


def expected(tick=50, triples=None):
    """Display strings for the frozen version, including its signed zeroes."""
    if triples is None:
        triples = inputs()[0]
    net = model(triples,tick)
    whole = sum(net.values())
    return {"fee":fixed(F(tick,1000),3)+"%", "positive":f"{sum(x>0 for x in net.values())} / {len(net)}",
            "combined":cents(whole), "cut":cents(whole-max(net.values())),
            "rows":[[d,"$"+a,"$"+b,cents(net[d])] for d,a,b in triples]}


def run():
    triples, midpoint, cases = inputs()
    html = read(OP / "review3/Pulse.html", REVIEW)
    packet = json.loads(re.search('id="package">(.*?)</script>',html,re.S)[1])
    assert packet["apple"] == triples
    for phrase in ["20 full sessions · Historical", "Apple was chosen using a later screen",
                   "hypothetical orders outside the 80¢ cap", "Across twenty $1 examples",
                   "Across 19 remaining examples", "Break-even was about 0.033% extra each way",
                   "No money was reinvested or withdrawn", "Ask · 17:38:10 UTC", "Bid · 17:53:10 UTC",
                   'id="friction" min="0" max="20" step="0.1" value="5"',
                   "const model=(a,b,z)=>b/a*(1-z)-(1+z)", "values.filter(x=>x>0)",
                   "sum-Math.max(...values)", "fmt(Math.abs(x)*100,3,3)"]:
        assert phrase in html, phrase
    pre = sum(model(triples,0).values())
    zero = pre*10000/(40+pre)
    assert F("3.2") < zero < F("3.3")
    assert [c["rate"] for c in cases] == [0,5,20]
    for c in cases:
        net = model(triples,c["rate"]*10)
        total = sum(net.values())
        best = max(net,key=net.get)
        assert c["matched"] == len(net) == 20 and c["best_day"] == best == "2026-12-16"
        assert c["positive"] == sum(x>0 for x in net.values()) and c["negative"] == sum(x<0 for x in net.values())
        assert c["net_by_day"] == {d:fixed(x,10) for d,x in net.items()}
        amounts = dict(before_fees=pre, break_even_bps=zero, midpoint_change=midpoint,
            best_dollars=net[best], charges=pre-total, full_net=total, matched_net=total,
            excluding_best=total-net[best], mean_percent=100*total/len(net), spread_cost=midpoint-pre)
        for key,value in amounts.items():
            assert c[key] == fixed(value,10), (c["rate"],key,c[key],fixed(value,10))
    tiny = []
    for tick in range(201):
        net = model(triples,tick)
        assert max(net,key=net.get) == "2026-12-16"
        assert (sum(net.values())>0) == (tick <= 32)
        assert (sum(net.values())-max(net.values())>0) == (tick <= 18)
        tiny += [(tick,d,cents(x)) for d,x in net.items() if 0<abs(x)<F(1,200000)]
        # Independently compare rational charges with the displayed formula in binary64.
        rate = (tick/10)/10000
        values = [float(b)/float(a)*(1-rate)-(1+rate) for d,a,b in triples]
        total = 0.0
        for x in values:
            total += x
        displayed = [*values, total, total-max(values)]
        exact = [*net.values(), sum(net.values()), sum(net.values())-max(net.values())]
        for x,y in zip(displayed,exact,strict=True):
            assert (x>0) == (y>0) and (x<0) == (y<0)
            assert (y*100000).denominator != 2
            assert f"{abs(x)*100:.3f}" == fixed(abs(y)*100,3)
    assert [x[0] for x in tiny] == [3,23,26,78,107,108]
    return {"break_even_bps":fixed(zero,10),"best":"2026-12-16","tiny":tiny,
            "states": [{k:v for k,v in expected(i,triples).items() if k!="rows"} for i in (0,32,33,50,200)]}


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))
