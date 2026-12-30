"""Run python -B -I -S test.py. No price or simulation modules."""
from collections import Counter
from copy import deepcopy
from fractions import Fraction as F
from pathlib import Path
from runpy import run_path
import sys

lib = run_path(str(Path(__file__).with_name("module.py")))
start, hour, iso = lib["START"], lib["H"], lib["iso"]
key = lib["identity"]
limit = F("0.62")


def rejected(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("Contradiction accepted")


def purchase(feed, when, symbol, sale):
    return dict(signal=feed, micro="0", symbol=symbol, decision=iso(start+when*hour),
                entry=iso(start+(when+1)*hour), exit=iso(start+sale*hour))


def synthetic():
    active, status, links = lib["active"], lib["status"], lib["links"]
    k, b = "kucoin", "binance"
    a, c, e = purchase(k, 0, "BTC", 8), purchase(b, 6, "SOL", 20), purchase(k, 12, "ETH", 25)
    orders = {key(t): t for t in (a,c,e)}
    d0, d6, d12 = (r["decision"] for r in (a,c,e))
    assert active([a], a["exit"]) is a
    assert active([a], iso(start+9*hour)) is None
    assert active([a], d0) is None
    rejected(active, [a,c], a["exit"])
    hist = {(b,"0",d0): ("","blank",None,limit), (k,"0",d6): ("SOL","busy",a,limit),
            (b,"0",d12): ("ETH","busy",c,limit)}
    chain = links(hist, orders)
    assert [(chain[key(r)]["root"],chain[key(r)]["depth"]) for r in (a,c,e)] == [(d0,"0"),(d0,"1"),(d0,"2")]
    # A different nomination takes priority but the earlier position must remain visible.
    hist[k,"0",d6] = ("","blank",a,limit)
    changed = links(hist, orders)
    assert (changed[key(c)]["cause"], changed[key(c)]["active_decision"]) == ("nomination",d0)
    assert (changed[key(e)]["root"],changed[key(e)]["depth"]) == (d6,"1")
    hist[k,"0",d6] = ("SOL","busy",None,limit)
    rejected(links, hist, orders)
    # Different coins at a single decision represent a single root date.
    other = purchase(b, 0, "SOL", 13)
    dx = {(b,"0",d0):("SOL","bought",None,limit), (k,"0",d0):("BTC","bought",None,limit)}
    both = links(dx, {key(a):a, key(other):other})
    assert {r["root"] for r in both.values()} == {d0}
    # An earlier shared purchase may block only one feed when its sale times diverge.
    other["symbol"] = "BTC"
    dx[b,"0",d0] = ("BTC","bought",None,limit)
    dx[b,"0",d12] = ("ETH","busy",other,limit)
    shared = {key(a):a, key(other):other, key(e):e}
    assert links(dx,shared)[key(e)]["root"] == d0
    other["exit"] = a["exit"]
    rejected(links, dx, shared)
    for state, cap, expected in (("close",limit,"size"), ("open",limit,"execution_price"),
                                 ("close",F(".42"),"cash"), ("late",limit,"horizon")):
        trial = {(b,"0",d0):("BTC",state,None,cap)}
        assert links(trial,{key(a): a})[key(a)]["cause"] == expected
    assert status("", a, start, None, "blank", limit, 0) == "blank"
    rejected(status, "SOL", a, start, c, "bought", limit, 0)
    rejected(status, "SOL", None, start, None, "busy", limit, 0)
    rejected(status, "SOL", None, start, None, "missing", limit, 0)
    rejected(status, "SOL", None, start, c, "bought", F(".42"), 0)
    assert status("SOL",None,lib["END"]-25*hour,None,"late",limit,0) == "late"
    print("21 synthetic cause, status and occupancy checks passed")


def audit():
    expected = lib["reconstruct"]()
    assert len(expected) == 140
    ref = lib["analyze"](expected[::-1])
    assert len(ref) == 4
    for m in ("0", "200"):
        differences = [r for r in expected if r["micro"] == m and r["pair"] == "unshared"]
        assert Counter(r["cause"] for r in differences) == {"nomination":9, "occupancy":7}
        assert len({r["root"] for r in differences}) == 9
        assert max(int(r["depth"]) for r in differences) == 3
        assert sum(bool(r["active_decision"]) and r["cause"] == "nomination" for r in differences) == 1
        for f in lib["OTHER"]:
            group = [r for r in differences if r["signal"] == f]
            actual = ref[f+"|"+m]
            assert len(group) == actual["unshared"] == 8
            assert actual["roots"] == len({r["root"] for r in group})
            assert F(actual["net24"]) == sum(F(r["credit"])-F(r["debit"]) for r in group)
            assert F(actual["gross1"]) == sum(F(r["units"])*(F(r["marks"][1]["raw_exit"])-F(r["o1"])) for r in group)
            assert F(actual["wait"]) == sum(F(r["units"])*(F(r["o1"])-F(r["c1"])) for r in group)
    compare = lib["compare"]
    rejected(compare, expected[:-1], expected)
    rejected(compare, [expected[0],*expected], expected)
    fields = ("pair","other_pick","other_status","active_decision","active_symbol","active_exit",
              "cause","root","depth","c1","o1","settled","net","credit")
    for field in fields:
        rejected(compare, [expected[0] | {field:"wrong"}, *expected[1:]], expected)
    changed = deepcopy(expected[0])
    changed["marks"][1]["gross"] = ".123"
    rejected(compare, [changed,*expected[1:]], expected)
    rejected(lib["movements"], changed)
    print("Five archived hashes, 1,952 reviews, 140 sales, 560 marks, 18 invalid records rejected")
    print(ref)


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3,12) and sys.dont_write_bytecode
    assert sys.flags.isolated and sys.flags.no_site
    synthetic()
    audit()
