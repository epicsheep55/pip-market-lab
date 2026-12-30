"""PIP-210 synthetic stress tests. No stored market prices."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import adaptive
import preflight
from independent import (Missing, active, affordable, observe, passive, required, result, signal, summarize)
from source import Bar, NAMES, SCALE, need


def fixture(op=100, lo=None, end=None, buyer=40, quote=100):
    end = op if end is None else end
    lo = min(op, end) if lo is None else lo
    return Bar(op * SCALE, max(op, end) * SCALE, lo * SCALE, end * SCALE,
               quote * SCALE, 1, buyer * SCALE)


def tests():
    checks = []
    def verify(title, condition):
        need(condition, title)
        checks.append(title)
    def no_price(title, f):
        try:
            f()
        except Missing as e:
            verify(title, e.hour == 2 and e.name == "BNB")
            return
        raise ValueError("incorrect missing price handling")
    baseline = {s: {h: fixture() for h in range(-168, 0)} for s in NAMES}
    for sym, q in zip(NAMES[:5], [60, 60, 65, 50, 45]):
        baseline[sym][-3] = fixture(end=95)
        baseline[sym][-2] = baseline[sym][-1] = fixture(95, buyer=q)
    expected = [("ETH", "SOL"), ("BNB", "SOL"), ("BTC", "SOL")]
    verify("five-name decline, block lengths, ties and non-reversing peer",
           signal(baseline, 0) == signal(baseline, 0, True) == expected)
    baseline["BNB"][0] = fixture(1)
    baseline["TAO"][1] = fixture(900)
    verify("future prices never entered screen", signal(baseline, 0) == expected)
    baseline["ETH"][-1] = fixture(96, buyer=65)
    baseline["TAO"][-1] = fixture(96, buyer=45)
    verify("closest ratio peer", signal(baseline, 0)[0] == ("ETH", "TAO"))
    baseline["ETH"][-1] = fixture(98, buyer=65)
    verify("insufficient room for higher charges", signal(baseline, 0) == expected[1:])
    baseline["BNB"][-1] = fixture(95, buyer=90, quote=200)
    verify("quote-weighted later block at exactly half", signal(baseline, 0) == [("BTC", "BNB")])
    for h in range(-26, -2):
        baseline["BTC"][h] = baseline["BTC"][h]._replace(buyer=50 * SCALE)
    verify("equal initial buyer and seller quantities", signal(baseline, 0) == [])
    baseline["BTC"][-26] = fixture(buyer=49)
    verify("oldest eligible row counts", signal(baseline, 0) == [("BTC", "BNB")])
    baseline["TAO"][-3] = fixture()
    verify("only four declining", signal(baseline, 0) == [])
    baseline["TAO"][-3] = fixture(95)
    del baseline["ZEC"][-168]
    verify("seventh history incomplete", signal(baseline, 0) == [])

    verify("charge flooring on flat price", [result(1, c) for c in ("lower", "standard", "higher")] ==
           [-1860, -8678, -18585])
    for cost in ("lower", "standard", "higher"):
        debit = required(cost)
        verify(cost + " exact budget boundary", affordable(10 * debit, 2, debit) and
               not affordable(10 * debit - 1, 0, debit))
    verify("cash reserves and 82-cent cap", not affordable(10_000_000, 0, 820001) and
           not affordable(8_000_000, 12, required("standard")))

    tape = {s: {h: fixture() for h in range(42)} for s in NAMES}
    tape["BNB"][6] = fixture(lo=85)
    tape["BTC"][6] = fixture(70)
    tape["ETH"][25] = fixture(70, lo=10)
    tape["SOL"][37] = fixture(lo=10)
    tape["TAO"][1] = fixture(lo=70)
    cal = {d: [] for d in range(0, 42, 6)}
    cal[0] = [(n, "TAO") for n in NAMES[:4]]
    cal[6] = [("BNB", None), ("SOL", None)]
    cal[12] = [("BNB", None), ("SOL", None)]
    cal[18] = [("ETH", None), ("XRP", None)]
    cal[30] = [("XRP", None)]
    paper = active(tape, cal, "standard", 0, 42, "recovery")
    core, more = summarize(tape, 0, 42, "standard", "testing", paper)
    verify("reservation capacity", core["decisions"][0][2] == ["order"] * 3 + ["full"])
    verify("opening and intrabar exits do not free current review",
           core["decisions"][1][2] == ["held", "full"])
    verify("two freed places can be reused later", core["decisions"][2][2] == ["order", "order"])
    verify("held and full precede late", core["decisions"][3][2] == ["held", "full"])
    verify("late order", core["decisions"][5][2] == ["late"])
    verify("opening gap before alphabetically earlier low",
           [s[1] for s in core["sales"][:2]] == ["BTCUSDT", "BNBUSDT"] and
           core["sales"][0][5] == result(.7, "standard") and core["sales"][1][5] == result(.85, "standard"))
    verify("gap on scheduled sale classified as time", core["sales"][2][4:] == ["time", result(.7, "standard")])
    verify("low on scheduled sale ignored", core["sales"][-1][4:] == ["time", result(1, "standard")])
    verify("entry-hour stop", all(peer[3:5] == [3600, "stop"] for peer in core["peers"]))
    verify("common peer observations counted separately", more["matched"] == 3 and more["unique_peers"] == 1)
    verify("low stop counts one additional hour of exposure", more["asset_hours"] == 5 + 6 + 3 * 24)
    verify("no positive contribution leaves omissions unchanged", all(v["net"] == core["net"]
           for v in more["without"].values()))
    holds = passive(tape, paper[0], 0, 42, "first")[0]
    verify("first distinct names and original entries without stops",
           [(t.d, t.name, t.k) for t in holds] == [(0, "BNB", 41), (0, "BTC", 41), (0, "ETH", 41)])
    del tape["BNB"][2]
    no_price("held gap cannot recover at next open", lambda: observe(tape, 0, "BNB"))
    no_price("passive position cannot cross gap", lambda: observe(tape, 0, "BNB", 41))
    del tape["BNB"][1]
    verify("missing opening is no fill", observe(tape, 0, "BNB") is None)
    refused = active(tape, cal, "standard", 0, 42, "recovery")
    verify("missing entry not replaced same decision",
           refused[1][0][2][-1] == "full" and refused[-1] == [[0, "BNB"]])
    verify("canceled order frees next review", refused[1][1][2][0] == "order")
    tape = {s: {h: fixture() for h in range(42)} for s in NAMES}
    for name in NAMES[:3]:
        tape[name][2] = fixture(1)
    budget = active(tape, cal, "standard", 0, 42, "recovery")
    verify("post-loss orders cannot shrink or add capital", budget[1][1][2] == ["budget", "budget"])
    tape["ETH"][2] = fixture(end=86)
    tape["ETH"][25] = fixture(125)
    one = [observe(tape, 0, "ETH")]
    info, aux = summarize(tape, 0, 42, "standard", "adaptive", (one, [], {}, []))
    verify("hour-close drawdown and settled drawdown differ",
           info["draw"] == 0 and aux["marked_draw"] == -result(.86, "standard"))
    verify("remove only winner", info["without_best"] == 0 and aux["without"]["sale"]["sales"] == 0)
    return {"archive": preflight.run(), "adaptations": adaptive.synthetic(),
            "adversarial": checks, "count": len(checks)}


if __name__ == "__main__":
    print(tests())
