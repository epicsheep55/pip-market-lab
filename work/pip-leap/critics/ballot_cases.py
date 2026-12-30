"""Run with python -B ballot_cases.py. Synthetic inputs only, no feed access.

The public panel accepts a rolling change, last, high, low and VWAP. These
fixtures derive the reported change from a synthetic open and last price.
No historical distribution or order eligibility is assumed.
"""
from collections import Counter
from dataclasses import replace
from importlib.util import module_from_spec, spec_from_file_location
from itertools import product
from pathlib import Path
import sys
from types import ModuleType

if __name__ != "__main__" or not __debug__:
    raise SystemExit("Run this standalone check with assertions enabled")
sys.dont_write_bytecode = True
SOURCE = Path(__file__).resolve().parents[2] / "pip-marks"


def load(name):
    path = SOURCE / (name.replace(".", "/") + ".py")
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# Standalone process. No package startup, HTTP implementation or runtime.
for stub in ("agents", "data", "httpx"):
    sys.modules[stub] = ModuleType(stub)
panel = load("agents.spot_panel")
teams = load("data.spot_teams")
public = load("data.spot_public")
research = load("core.spot_research")
T = 2_000_000
ages = (900, 750, 600, 450, 300, 150)


def quote(base="ETH", currency="USDT", o=100, h=104, l=99, c=103, v=102, at=T):
    assert l <= min(o,c,v) <= max(o,c,v) <= h
    return public.Spot(base+currency, base, currency, c, 100*(c-o)/o,
                       30_000_000,60_000,c-.01,c+.01,6000,6000,h,l,v,at,5)


def history(short=102.5, long=102, offsets=ages):
    return tuple((T-age, long if age >= 900 else short) for age in offsets)


btc, eth = quote("BTC"), quote()


def check(s=eth, past=None, ref=btc):
    p = panel.evaluate(s, teams.team_for(s.base), ref, history() if past is None else past, T)
    assert research._checked(p) == p["passed"]
    return p["yes"], p["waiting"], p["passed"]


# A worked 10 -> 9 -> 10. All non-price fields stay fixed.
falling = history(103.5,103.5)
assert check(eth, falling) == (10,0,True)
assert check(quote(o=104), falling) == (9,0,False)
assert check(quote(o=104), history(102.5,103.5)) == (10,0,True)
assert check(eth, ()) == (10,2,False)
assert check(eth, ref=None) == (11,1,False)
assert check(eth, (), None) == (9,3,False)
assert check(quote(o=104,h=114,l=100,c=107,v=105), history(106.5,106)) == (10,0,True)
assert check(replace(eth,bid_usd=999)) == (10,0,False)
assert check(replace(eth,bid=102.96,ask=103.04)) == (11,0,False)
assert check(replace(eth,minimum=None)) == check(eth) == (12,0,True)
aged = replace(eth,at=T-120)
assert check(aged) == (11,1,False)  # Review-clock anchors omit the 15m source window.
assert check(aged,tuple((t-120,v) for t,v in history())) == (12,0,True)
assert not research._sane(replace(eth,at=T-121),T)
assert check(quote(o=103,h=103,l=103,v=103)) == (0,12,False)
assert check(past=history(offsets=(900,749,600,450,300,150))) == (11,1,False)
assert check(past=history(offsets=(900,750,600,450,300,151))) == (10,2,False)
print("Worked OHLC, eligibility, staleness and gap cases passed")

# Construct a witness for every 10-bit nonmandatory vector for each rule set.
for key, rule in panel._RULES.items():
    base = min(teams._SYMBOLS[key] - {"BTC"})
    assert teams.team_for(base) == key and rule.rise_pct/.55 < rule.range_pct
    counts = Counter()
    for bits in product((False,True), repeat=10):
        vol, act, direction, position, above, limited, bid, ask, short, long = bits
        r, cap = rule.rise_pct, rule.range_pct
        rise = .75*r if limited else (r+.55*cap)/2
        c = 100+rise
        s = quote(base, o=c+(-.15 if direction else .15),
                  h=100+(1.12*rise if position else cap), l=100,
                  c=c, v=c+(-.2 if above else .2))
        s = replace(s, volume=rule.turnover if vol else rule.turnover/2,
                    trades=rule.trades if act else rule.trades//2,
                    bid_usd=rule.side if bid else rule.side/2,
                    ask_usd=rule.side if ask else rule.side/2)
        past = history(c+(-.2 if short else .2),c+(-.4 if long else .2))
        assert research._sane(s,T) and all(s.low <= v <= s.high for _, v in past)
        p = panel.evaluate(s,key,btc,past,T)
        assert tuple(v["vote"] for v in p["votes"]) == ("YES","YES")+tuple(
            "YES" if b else "NO" for b in bits)
        assert research._checked(p) == (sum(bits) >= 8)
        counts[p["yes"]] += 1
    assert [counts[i] for i in (9,10,11,12)] == [120,45,10,1]
    print(key, "tested",sum(counts.values()),"exact 9/10/11/12",120,45,10,1)


def focal(packet):
    return next(row for team in packet["teams"] for row in team["rows"] if row["base"]=="ETH")


def omitted(partial):
    engine = research.Research()
    for age in range(975,129,-65):
        engine.review([quote(c=102.5,at=T-age), quote("BTC",at=T-age)],T-age)
    if partial:
        engine.review([quote("BTC",at=T-65)],T-65)
    else:
        try:
            engine.review([],T-65)
        except ValueError as exc:
            assert str(exc) == "No fresh markets"
        else:
            raise AssertionError("Expected failed poll")
    return focal(engine.review([eth,btc],T))


partial, failed = omitted(True), omitted(False)
assert (partial["yes"],partial["waiting"],partial["passed"]) == (10,2,False)
assert (failed["yes"],failed["waiting"],failed["passed"]) == (12,0,True)
print("One partial omission vs a rejected empty review",partial["yes"],failed["yes"])


def warmed(spots):
    engine = research.Research()
    engine.teams["majors"].history = {s.symbol: history() for s in spots if s.base=="ETH"}
    return engine.review(spots,T)


both = warmed([eth, quote(currency="USDC"),btc])
only = warmed([eth,btc])
assert (focal(both)["quote"],focal(both)["yes"],focal(both)["passed"]) == ("USDC",11,False)
assert (focal(only)["quote"],focal(only)["yes"],focal(only)["passed"]) == ("USDT",12,True)
assert both["omissions"] == only["omissions"] == 0
assert (both["flagged"],only["flagged"]) == (0,1)
print("Losing ETHUSDC changed selected ETH from blocked to passed on USDT")
for age in (30,31,90):
    engine = research.Research()
    engine.teams["majors"].history = {eth.symbol: history()}
    assert focal(engine.review([eth,replace(btc,at=T-age)],T))["passed"]
    later = engine.review([replace(s,at=T+900) for s in (eth,btc)],T+900)
    major = next(t for t in later["teams"] if t["key"] == "majors")
    event = major["marks"]["recent"][0]
    assert event["state"] == "measured" and (event["edge"] is not None) == (age<=30)
print("A measured event lacks a BTC edge if its entry reference missed alignment")

# Test data filtering with in-memory ticker objects. Never call read or _download.
feed = public.PublicSpot()
feed._markets = {b+"USDT": (b,"USDT",5) for b in ["ETH","BTC"]+["X"+str(i) for i in range(98)]}
raw = dict(symbol="ETHUSDT",closeTime=T*1000,lastPrice="103",highPrice="104",
           lowPrice="99",weightedAvgPrice="102",bidPrice="102.99",askPrice="103.01",
           bidQty="100",askQty="100",quoteVolume="30000000",count=60000,priceChangePercent="3")
old = dict(raw,closeTime=(T-20)*1000)
bad = dict(raw,bidPrice="104")
stale = dict(raw,symbol="BTCUSDT",closeTime=(T-121)*1000)
single = feed._observations([old,bad,stale],T)
assert len(single)==1 and single[0].at==T-20 and feed.stale_count==1
pkt = research.Research().review(single,T)
assert (pkt["raw_pairs"],pkt["omissions"],pkt["panels"]) == (1,0,12)
two = feed._observations([raw,dict(raw,symbol="BTCUSDT")],T)
assert len(two)==2 and feed.stale_count==0
assert len(feed._observations([old,raw,raw],T))==1
assert warmed([eth,eth,btc])["omissions"]==2
print("Parser selected a valid older row. A 2/100 packet was usable with zero stale rows.")
