"""PIP-403 synthetic exit challenge. No market files or account state."""
from collections import Counter
from datetime import datetime, UTC
from decimal import Decimal as D
from fractions import Fraction as Q
from hashlib import sha256
from math import ceil, floor
from pathlib import Path
from runpy import run_path


root = Path(__file__).resolve().parents[1]
plan = root / "Plan.md"
code = root / "retest" / "primary.py"
plan_pin = sha256(plan.read_bytes()).hexdigest()
assert plan_pin == "15f38d96dee957f4b878a78446c3dcf5bd43df5e9002d84743064dbda9299060"
pin = sha256(code.read_bytes()).hexdigest()
print("Primary SHA-256", pin)
api = run_path(str(code))
evaluate, Unpriced = api["evaluate"], api["Unpriced"]
start = int(datetime(2001, 1, 31, 0, tzinfo=UTC).timestamp())
cap = D(".62")
terms = dict(minimum="1", maximum="100", step="1", tick=".0001",
             quote_min=".1", quote_max="100", min_funds=".1")
counts = Counter()


def t(h):
    return start + 3600*h


def stamp(h):
    return datetime.fromtimestamp(t(h), UTC).strftime("%Y-%m-%dT%H:00Z")


def fixture():
    bars = {t(h): dict(open=D(".5000"), low=D(".4900"), close=D(".5000"))
            for h in range(2, 26)}
    bars[t(-1)] = dict(close=D(".4990"))
    bars[t(2)]["open"] = D(".4990")
    bars[t(26)] = dict(open=D(".5100"), low=D(".1100"), close=D(".1200"))
    return bars


def oracle(micro, h, why, raw, quantity=1, entry_raw=None):
    # Rational price ticks and exact commissions, independent of Decimal context.
    tick = Q(1, 10000*quantity)
    entry = Q(entry_raw) if entry_raw is not None else Q("0.4990")/quantity
    buy = ceil(entry*Q(1001, 1000)/tick)*tick
    sell = floor(Q(raw)*Q(999, 1000)/tick)*tick
    debit = quantity*buy*Q(1001, 1000)+Q(micro, 1_000_000)
    credit = quantity*sell*Q(999, 1000)-Q(micro, 1_000_000)
    return dict(entry=stamp(2), exit=stamp(h), reason=why, units=quantity,
                buy=buy, sell=sell, debit=debit, credit=credit,
                net=credit-debit, gross=quantity*(Q(raw)-entry))


def priced(group, bars, micro, h, why, raw, q=1):
    rule = terms if q == 1 else terms | {"tick": ".00005"}
    status, sale = evaluate(start, cap, rule, bars, micro)
    reference = oracle(micro, h, why, raw, q, bars[t(2)]["open"])
    assert status == "ok" and sale == reference, (group, micro, h, sale, reference)
    counts[group] += 1
    return sale


def withhold(group, bars, micro):
    try:
        evaluate(start, cap, terms, bars, micro)
    except Unpriced as problem:
        assert problem.debit == Q("0.4999995")+Q(micro, 1_000_000), (group, problem)
        counts[group] += 1
    else:
        raise AssertionError(("expected unpaid debit", group, micro))


stop = D(".424575")
normal = []
for micro in (0, 200):
    normal.append(priced("scheduled opening", fixture(), micro, 26, "time", ".5100"))
    assert normal[-1]["sell"] == D(".5094") and normal[-1]["buy"] == D(".4995")
    for h in range(2, 26):
        bars = fixture()
        bars[t(h)]["low"] = stop
        if h < 25:
            bars[t(h+1)] = dict(open=".1100", low=".1000", close=".1200")
        result = priced("first touch", bars, micro, h, "stop", stop)
        assert result["sell"] == D(".4241")
        bars = fixture()
        bars[t(h)]["low"] = D(".4245750000000000000000000001")
        priced("one increment above", bars, micro, 26, "time", ".5100")
        if h != 2:
            bars[t(h)] = dict(open=".4000", low=".3000", close=".4400")
            priced("worse opening gap", bars, micro, h, "stop", ".4000")
    bars = fixture()
    bars[t(26)] = dict(open=D(".4000"))
    priced("expiry gap before low", bars, micro, 26, "time", ".4000")
    for opening, last, buy, sell in (
            (".5000", ".5000", ".5005", ".4995"),
            (".5000000000000001", ".4999999999999999", ".5006", ".4994")):
        bars = fixture()
        bars[t(2)]["open"], bars[t(26)]["open"] = D(opening), D(last)
        result = priced("tick edge", bars, micro, 26, "time", last)
        assert result["buy"] == D(buy) and result["sell"] == D(sell)
    for opening in (".424575", ".4850"):
        bars = fixture()
        bars[t(25)] = dict(open=opening, low=".3100", close=".4900")
        priced("gap threshold minimum", bars, micro, 25, "stop", stop)
    bars = fixture()
    bars[t(1)] = dict(open=D(".4990"), low=D(".1000"), close=D(".1000"))
    priced("prior low ignored", bars, micro, 26, "time", ".5100")
    for h in (2, 25):
        bars = {key: row for key, row in fixture().items() if key <= t(h)}
        bars[t(h)]["low"] = stop
        del bars[t(h)]["close"]
        priced("no post-stop marks", bars, micro, h, "stop", stop)
    bars = fixture()
    for row in bars.values():
        for key in row:
            row[key] /= 2
    priced("two units one fee", bars, micro, 26, "time", ".2550", 2)
    bars[t(25)]["low"] = stop/2
    priced("two units one fee", bars, micro, 25, "stop", stop/2, 2)

    for h in range(2, 26):
        for field in ("low", "close"):
            bars = fixture()
            del bars[t(h)][field]
            withhold("missing held marks", bars, micro)
    for h in (3, 25, 26):
        bars = fixture()
        if h < 26:
            bars[t(h)]["low"] = stop
        del bars[t(h)]["open"]
        withhold("missing sale opening", bars, micro)
    for h in (2, 25):
        bars = fixture()
        bars[t(h)]["close"] = D("NaN")
        withhold("bad close", bars, micro)
    for h in (25, 26):
        bars = fixture()
        bars[t(h)] = dict(open=".0500", low=".0300", close=".0600")
        withhold("below minimum sale", bars, micro)
    bars = fixture()
    del bars[t(26)]
    bars[t(27)] = dict(open=".5500", low=".5500", close=".5500")
    withhold("no later substitution", bars, micro)

assert normal[0]["net"] - normal[1]["net"] == D(".0004")

# A failed second sale must preserve the first settled gain and the exact
# outstanding buy debit. Re-using the failed appointment cannot turn it into cash.
for micro in (0, 200):
    for h, field in ((2, "close"), (25, "low"), (26, "open"), (26, "outside minimum")):
        second = fixture()
        if field == "outside minimum":
            second[t(h)]["open"] = D(".05")
        else:
            del second[t(h)][field]
        bars = fixture() | {k+30*3600: row for k, row in second.items()}
        prices = api["Prices"]({("invented", "SOL"): bars}, {"SOL": terms})
        schedule = {t(j): ("SOL" if j in (0, 30) else "") for j in range(0, 60, 6)}
        first = oracle(micro, 26, "time", ".5100")
        for reuse in (False, True):
            row, receipts, reviews, issue = api["account"](
                start, t(60), ("full", "invented", micro), schedule, (D(8), D(8)), prices)
            assert len(receipts) == 1 and receipts[0]["settled"] == 8+first["net"]
            assert issue["debit"] == first["debit"] == row["outstanding_debit"]
            assert row["remaining_cash"] == 8+first["net"]-first["debit"]
            assert row["cash"] == row["no_best"] == row["no_asset"] == ""
            assert row["unresolved"] == row["missing"] == 1
            assert reviews[-1]["status"] == "unresolved"
            counts["reused unpaid debit" if reuse else "first unpaid debit"] += 1

assert sha256(code.read_bytes()).hexdigest() == pin
for key, n in counts.items():
    print(key, n)
print("Total cases passed", sum(counts.values()))
