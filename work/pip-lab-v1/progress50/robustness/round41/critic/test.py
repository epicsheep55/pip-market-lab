"""Python 3.12 -B -I -S. Synthetic challenges by default, optional frozen archive check."""
from fractions import Fraction as F
from pathlib import Path
from runpy import run_path
import json
import sys

lib = run_path(str(Path(__file__).with_name("module.py")))
d, h, unit = lib["FIRST"], lib["H"], lib["UNIT"]
payment, contrast, summarize = (lib[k] for k in ("payment", "contrast", "summarize"))


def refused(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("Expected rejection")


def stamp(t):
    return t.strftime("%Y-%m-%dT%H:00Z")


def timing():
    sale = dict(status="ok", reason="time", entry=stamp(d+h), exit=stamp(d+25*h),
                units=".006", buy="100.10", sell="99.90", debit=".6012006",
                credit=".5988006", net="-.0024", micro="0")
    # Preserve the incorrect first fixture as a deliberate challenge.
    refused(payment, sale | {"net":"-.0026"}, d)
    assert payment(sale,d) == (-2_400_000_000,d+25*h)
    assert payment(sale | dict(reason="stop",exit=stamp(d+h)),d)[1] == d+2*h
    assert payment(sale | dict(reason="stop",exit=stamp(d+24*h)),d)[1] == d+25*h
    for patch in ({"exit":stamp(d+24*h)}, {"reason":"stop"}, {"entry":stamp(d+2*h)},
                  {"status":"close"}, {"net":"0"}, {"credit":"0"}, {"micro":"200"}):
        refused(payment, sale | patch, d)
    assert lib["decision_time"](stamp(lib["END"]-30*h)) == lib["END"]-30*h
    refused(lib["decision_time"], stamp(lib["END"]-24*h))
    first = (d,d+25*h,unit,unit)
    touch = (d+24*h,d+49*h,0,-unit)
    gap = (d+48*h,d+73*h,-unit,0)
    assert summarize([first,touch])[1] == 1
    refused(summarize, [first,touch], True)
    assert summarize([first,gap], True)[1] == 0
    refused(summarize, [first,(d+18*h,d+43*h,unit,unit)])
    return 17


def arithmetic():
    empty = dict.fromkeys(lib["COINS"])
    lone = empty | {"BTC":(3,d+4*h)}
    assert contrast("BTC",empty) is None
    assert contrast("BTC",lone) is None
    assert contrast("ETH",lone) is None
    # A ZEC peer stays in a non-ZEC nomination. The last peer defines
    # the exposure boundary even if the nominee stopped early.
    terms = lone | {"ZEC":(1,d+25*h), "ETH":(0,d+5*h), "SOL":(0,d+3*h)}
    assert contrast("BTC",terms) == (180,20,d+25*h)
    refused(contrast,"BTC",{"BTC":(2,d+h)})
    # Strict gap wins, cash wins and ties differ, even at one trillionth.
    sample = [(d, d+25*h, 0, -60), (d+24*h, d+49*h, 60, 60),
              (d+48*h,d+73*h, -60, 0)]
    result, _ = summarize(sample)
    assert result == {"n":3, "picked":"0", "peer":"0", "diff":"0", "wins":1, "cash_wins":1}
    # Per-decision peer means get equal weight even with unequal peer counts.
    dense = empty | {"BNB":(3,d+25*h), "BTC":(3,d+25*h), "SOL":(4,d+25*h), "ZEC":(3,d+25*h)}
    thin = empty | {"BNB":(1,d+49*h), "ETH":(-1,d+49*h)}
    entries = []
    for start, options in ((d,dense), (d+24*h,thin)):
        a,b,end = contrast("BNB", options)
        entries.append((start,end,a,b))
    observed, _ = summarize(entries)
    assert F(observed["peer"]) == F(7,6*10**12)
    assert F(observed["picked"]) == F(2,10**12)
    assert F(observed["diff"]) == F(5,6*10**12)
    return 9


def archive():
    data, touches = lib["rebuild"]()
    assert len(data) == 64 and json.loads(json.dumps(data)) == data
    for window in ("full","restart"):
        for cohort in ("all","other"):
            group = {k:v for k,v in data.items() if k.startswith(window+"|") and k.endswith("|"+cohort)}
            assert len(group) == 16
            count = sum(v["n"] for v in group.values())
            cash = sum(F(v["picked"]) > 0 for v in group.values())
            peer = sum(F(v["diff"]) > 0 for v in group.values())
            both = sum(min(F(v["picked"]),F(v["diff"])) > 0 for v in group.values())
            print(window,cohort, "decisions",count,"cash",cash,"peer",peer,"both",both,
                  "endpoint contacts",sum(touches[k] for k in group))


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3,12) and sys.dont_write_bytecode
    assert sys.flags.isolated and sys.flags.no_site and sys.argv[1:] in ([],["archive"])
    print(timing(), "timing and payment checks,", arithmetic(), "weight and sign checks")
    if sys.argv[1:]:
        archive()
