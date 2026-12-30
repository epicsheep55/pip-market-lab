"""Closed synthetic checks. This command never loads historical candles."""
from pathlib import Path
from decimal import Decimal as D
import runpy
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent
sim = SimpleNamespace(**runpy.run_path(str(ROOT / "replicate.py")))
results = []


def test(name, check):
    if not check:
        raise AssertionError(name)
    results.append(name)


def fail(name, call):
    try:
        call()
    except ValueError:
        results.append(name)
        return
    raise AssertionError(name)


def bars():
    header = "epoch,open,high,low,close,volume,turnover\n"
    row = "0,1,3,1,2,1,2\n"
    parse = lambda lines: sim.parse_hours((header + lines).encode(), 0, 7200)
    valid, audit = parse(row)
    test("hourly missing value distinct", audit == {"valid": 1, "invalid": [], "missing": [3600]})
    test("opening low and close fields", valid[0] == (D(1), D(1), D(2)))
    fail("duplicate epoch", lambda: parse(row * 2))
    fail("decreasing epochs", lambda: parse("3600" + row[1:] + row))
    fail("off grid", lambda: parse("3599" + row[1:]))
    fail("exclusive bound", lambda: parse("7200" + row[1:]))
    fail("wrong number of fields", lambda: parse("0,1,2\n"))
    fail("bad epoch", lambda: parse("e" + row[1:]))
    fail("wrong header", lambda: sim.parse_hours(b"wrong\n", 0, 7200))
    for field, value in [(1, ""), (1, "garbage"), (2, "1"), (3, "2"), (4, "NaN"),
                         (4, "Inf"), (5, "0"), (6, "-2")]:
        cols = row.strip().split(",")
        cols[field] = value
        values, counts = parse(",".join(cols))
        test(f"invalid numeric field {field} = {value!r}",
             values == {} and counts == {"valid": 0, "invalid": [0], "missing": [3600]})


def ranks():
    flat = sim.features([1.0] * 25)
    up = sim.features(list(map(float, range(1, 26))))
    drop = sim.features([2.0] * 24 + [1.0])
    test("flat RSI z", flat.rsi == .5 and flat.z == 0)
    test("RSI population denominator", drop.rsi == 0 and abs(drop.z + 23 ** .5) < 1e-12)
    test("six and 24 changes", up.ret24 == 24 and up.ret6 == 25 / 19 - 1)
    book = dict.fromkeys(sim.SYMBOLS[::-1], flat)
    book.update(SOL=up, ETH=up, XRP=up, BTC=up)
    test("4 of 7 gains neutral", sim.nominee(book) is None)
    book["TAO"] = up
    test("rise ties alphabetical", sim.nominee(book) == "BTC")
    book["BNB"] = sim.Features(25, 0, 0, 0)
    test("no six-hour gain", sim.nominee(book) == "BTC")
    book = dict.fromkeys(sim.SYMBOLS, flat)
    book.update(ETH=drop, ZEC=drop, SOL=up, XRP=up)
    test("2 of 7 gains down", sim.nominee(book) == "ETH")
    book.update(ETH=sim.Features(-1, 0, -1.75, .2), ZEC=sim.Features(-1, 0, -3, .4))
    test("strict z and RSI thresholds", sim.nominee(book) is None)
    hist = {s: {h * H: sim.Bar(D(1), D(1), D(h + 200)) for h in range(-168, 7)} for s in sim.SYMBOLS}
    signals = sim.nominations(hist, 0, 7 * H)
    test("all 168 hours no future requirement", signals[None][0] == "BNB")
    test("rerank earliest after deletion", signals["BNB"][0] == "BTC")
    del hist["ZEC"][-168 * H]
    signals = sim.nominations(hist, 0, 7 * H)
    test("missing oldest close blocks main and leave-one-out", all(0 not in v for v in signals.values()))
    test("resume after gap leaves history", signals[None][6 * H] == "BNB")
    del hist["ETH"][0]
    signals = sim.nominations(hist, 0, 7 * H)
    test("gap inside excluded name blocks six", not signals["ETH"])


def costs():
    a = sim.Direction(spec["SOL"], 10, "lot")
    b = sim.Direction(spec["SOL"], 0, "lot")
    test("exact quote product and quote fee", a.buy(D(8), D(100)) == (D(".006"), D("100.10"), D(".6012006")))
    test("adverse tick up", a.buy(D(8), D("100.01")).price == D("100.12"))
    test("adverse tick down", a.proceeds(D(".006"), D("100.01"))[0] == D("99.90"))
    test("fee included before lot rounding", b.buy(D(8), D(62)).units == D(".009"))
    test("10 percent cap binds", b.buy(D(5), D(90)).units == D(".005"))
    test("minimum budget after fee", b.buy(D("4.2"), D(210)) is None)
    test("entry floor inclusive", b.buy(D("4.2042"), D(210)).debit == D(".42042"))
    test("entry floor lost to rounding", b.buy(D(8), D("209.99")) is None)
    test("sale below entry floor above venue floor", b.proceeds(D(".002"), D(50))[1] == D(".0999"))
    test("subminimum amount after opening gap", b.proceeds(D(".002"), D("49.99")) is None)
    test("sale units wrong step", b.proceeds(D(".0021"), D("100.00")) is None)
    test("unaffordable base minimum", sim.Direction(spec["TAO"], 10, "lot").buy(D(8), D(175)) is None)
    test("fractional omits base minimum", sim.Direction(spec["TAO"], 10, "frac").buy(D(8), D(175)).debit == D(".62"))
    test("fractional honors principal floor", sim.Direction(spec["TAO"], 10, "frac").buy(D("4.2"), D(175)) is None)
    synthetic = spec["SOL"]._replace(min_value=D(".55"))
    test("stress gate tighter than entry value", sim.Direction(synthetic, 10, "lot").buy(D(8), D(100)) is None)


def walk():
    def bar(p=100, low=None, close=None):
        return sim.Bar(D(p), D(p if low is None else low), D(p if close is None else close))

    def run(picks=None, hours=60, bp=0, kind="lot", removed=(), changes=None):
        path = {t * H: bar() for t in range(-1, hours)}
        for t in removed:
            del path[t * H]
        for t, row in (changes or {}).items():
            path[t * H] = row
        proposals = {h * H: "SOL" for h in range(0, hours, 6)} if picks is None else picks
        return sim.simulate({"SOL": path}, spec, proposals, (0, hours * H), bp, kind)

    flat = run(bp=10)
    test("two nominal sales and no compounding leakage", flat["cash"] == D("7.9952"))
    test("ten reviews and eight overlaps", flat["busy"] == 8 and flat["reviews"] == flat["signals"] == 10)
    test("marked and settled decline", flat["settled_dd"] == flat["marked_dd"] == D(".0048"))
    test("ordinary timing", [r[3] // H for r in flat["sales"]] == [25, 55])
    test("strict right boundary", run(hours=25)["late"] == 5 and not run(hours=25)["sales"])
    test("unseen hour between decision and order", run(removed=[0]) == run())
    test("missing pre-close history", run(picks={})["missed_history"] == 10)
    test("missing entry cancels without debit", run(picks={0: "SOL"}, removed=[1])["cash"] == 8)
    test("entry refusal counting", run(picks={0: "SOL"}, removed=[1])["missed_entry"] == 1)
    test("unaffordable previous close", run(picks={0: "SOL"}, changes={-1: bar(350)})["rejected_close"] == 1)
    test("unaffordable delayed price", run(picks={0: "SOL"}, changes={1: bar(350)})["rejected_open"] == 1)
    test("resize on cheaper delayed price", run(changes={1: bar(80)})["sales"][0][5] == D(".007"))
    test("resize on more expensive delayed price", run(changes={1: bar(120)})["sales"][0][5] == D(".005"))
    test("stop starts in entry hour", run(changes={1: bar(100, 85)})["sales"][0][3:5] == [H, "stop"])
    test("stop uses adjusted entry", run(bp=10, changes={1: bar(100, "85.08")})["sales"][0][4] == "stop")
    test("gap prices worse than threshold", run(changes={6: bar(70)})["sales"][0][7] == 70)
    test("same-hour overlap after stop", run(changes={6: bar(70)})["sales"][1][0] == 12 * H)
    test("no sale-hour low or close", run(changes={25: bar(100, 1, 1)}) == run())
    for i in (2, 24, 25):
        missing = run(removed=[i])
        test(f"held or exit hour {i} absent freezes", missing["unresolved"] == i * H and
             missing["cash"] is None and missing["net"] is None and missing["closed_net"] == 0 and
             missing["reviews"] == 1)
    test("stop below venue minimum freezes", run(changes={12: bar(10)})["unresolved"] == 12 * H)
    test("missing later exit retains only booked result", run(removed=[55])["closed_net"] == D("-.0012"))
    test("passive does not stop", run(kind="sol", changes={10: bar(70)})["sales"][0][3] == 59 * H)
    test("passive full history", run(kind="sol", removed=[20])["unresolved"] == 20 * H)
    test("passive prior close necessary", run(kind="sol", removed=[-1])["cash"] is None)
    test("passive mark below minimum skips", run(kind="sol", changes={5: bar(10)})["missing_marks"] == 1)
    test("passive sale below venue minimum", run(kind="sol", changes={59: bar(10)})["cash"] is None)
    test("mark on pre-exit close", run(changes={24: bar(100, 100, 200)})["marked_dd"] > D(".59"))


def omissions():
    bars = {i * H: sim.Bar(D(102), D(102), D(102)) for i in range(-1, 61)}
    for x in (25, 55):
        bars[x * H] = sim.Bar(D(120), D(120), D(120))
    hist = {"SOL": bars, "BNB": bars}
    picks = {0: "SOL", 30 * H: "BNB"}
    window = (0, 60 * H)
    record = sim.simulate(hist, spec, picks, window, 0, "lot")
    settings = {"BNB": {6 * H: "SOL"}}
    sim.challenges(hist, spec, settings, window, 0, "lot", record)
    test("ties earliest profitable sale", record["best_d"] == 0)
    test("ties alphabetical positive constituent", record["best_asset"] == "BNB")
    test("one omitted sale no replacement", record["no_best"] == 8 + record["closed_net"] / 2)
    test("new ranking different calendar", record["rerank"]["sales"][0][0] == 6 * H)


if __name__ == "__main__":
    sim.verify(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "Python 3.12 -B required")
    spec = sim.load_rules()
    H = sim.HOUR
    bars()
    ranks()
    costs()
    walk()
    omissions()
    print(f"Passed {len(results)} synthetic checks")
    if "--record" in sys.argv:
        sim.write(ROOT / "Tested.json", dict(at=sim.utc_now(), passed=len(results), checks=results,
                                            calculator=sim.digest(ROOT / "replicate.py"),
                                            fixtures=sim.digest(ROOT / "fixtures.py")))
