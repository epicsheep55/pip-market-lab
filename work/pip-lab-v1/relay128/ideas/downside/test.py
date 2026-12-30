"""PIP-440. Independent integer/fraction checks with no historical data."""
from collections import Counter
from datetime import datetime, UTC
from decimal import Decimal as D
from fractions import Fraction as Q
from hashlib import sha256
from math import ceil, floor
from pathlib import Path
from runpy import run_path


team = Path(__file__).resolve().parents[1]
code = team / "retest" / "primary.py"
assert sha256((team / "Plan.md").read_bytes()).hexdigest() == (
    "2f119085be8247023607919b927adcd4301deb439901a97d8360056c38d910a6")
pin = sha256(code.read_bytes()).hexdigest()
assert pin == "6558f6aaa125f8687b1e0f1004196800539ec3b18b3649280e2887bae44a95b8"
print("Primary SHA-256", pin)
api = run_path(str(code))
duration, evaluate, Unpriced = api["duration"], api["evaluate"], api["Unpriced"]
base = int(datetime(2001, 1, 31, tzinfo=UTC).timestamp())
terms = dict(minimum=".01", maximum="10", step="1", tick=".0001",
             quote_min=".10", quote_max="100", min_funds=".10")
cap = D(".62")
threshold = D(".424575")
counts = Counter()


def t(i):
    return base + 3600*i


def stamp(i):
    return datetime.fromtimestamp(t(i), UTC).strftime("%Y-%m-%dT%H:00Z")


def bars(entry=".4990"):
    b = {t(i): dict(open=D(".50"), low=D(".49"), close=D(".50")) for i in range(1,74)}
    b[t(-1)] = dict(close=D(entry))
    b[t(1)].update(open=D(entry), low=min(D(entry), D(".49")))
    b[t(25)]["open"] = D(".5100")
    b[t(73)] = dict(open=D(".5400"), low=D(".11"), close=D(".12"))
    return b


def expected(fee, raw_buy, raw_sell, h, reason, units=1, tick=".0001"):
    q, grid, fixed = Q(units), Q(tick), Q(fee, 1_000_000)
    buy = grid * ceil(Q(raw_buy)*Q(1001,1000)/grid)
    sell = grid * floor(Q(raw_sell)*Q(999,1000)/grid)
    debit = q*buy*Q(1001,1000)+fixed
    credit = q*sell*Q(999,1000)-fixed
    return dict(entry=stamp(1), exit=stamp(h), reason=reason, units=q, buy=buy,
                sell=sell, debit=debit, credit=credit, net=credit-debit,
                gross=q*(Q(raw_sell)-Q(raw_buy)))


def sale(label, b, fee, hold, raw, at, *, rule=terms, q=1, budget=cap):
    status, result = evaluate(base, budget, rule, b, fee, hold)
    ref = expected(fee, b[t(1)]["open"], raw, at, "time" if at == hold+1 else "stop", q, rule["tick"])
    assert status == "ok" and all(result[k] == v for k, v in ref.items()), (label, result, ref)
    assert result["debit"] <= budget
    counts[label] += 1
    return result


def withhold(label, b, fee, hold, paid=True):
    try:
        evaluate(base, cap, terms, b, fee, hold)
    except Unpriced as error:
        assert error.debit == (Q(".4999995") + Q(fee,1_000_000) if paid else 0), label
        counts[label] += 1
        return
    raise AssertionError(("expected an unpriced outcome", label))


for n in range(8):
    assert duration("",n) == 0
    counts["blank"] += 1
for n in (4,5,6,7):
    assert duration("SOL",n) == (72 if n == 7 else 24)
    counts["branch"] += 1

for hold in (24,72):
    expiry = hold+1
    final = ".5100" if hold == 24 else ".5400"
    for fee in (0,200):
        # Every stop hour must include a touch but exclude a near miss.
        for i in range(1,expiry):
            b = bars()
            b[t(i)]["low"] = threshold
            b[t(i+1)] = dict(open=".1100", low=".1000", close=".11")
            assert sale("first touch", b, fee, hold, threshold, i)["sell"] == D(".4241")
            b = bars()
            b[t(i)]["low"] = D(".4245750000000000000000000001")
            sale("above threshold", b, fee, hold, final, expiry)
            if i > 1:
                b[t(i)] = dict(open=".4000", low=".21", close=".45")
                sale("worse gap", b, fee, hold, ".4000", i)
                del b[t(i)]["open"]
                withhold("unknown gap opening", b, fee, hold)
            for field in ("low", "close"):
                b = bars()
                del b[t(i)][field]
                withhold("missing held marks", b, fee, hold)
            b = {k:v for k,v in bars().items() if k <= t(i)}
            b[t(i)]["low"] = D(".40")
            del b[t(i)]["close"]
            sale("stop before close", b, fee, hold, threshold, i)

        # At expiry the low is irrelevant. A later opening cannot replace it.
        b = bars()
        b[t(expiry)] = dict(open=".4000", low=".1000", close=".20")
        sale("expiry priority", b, fee, hold, ".4000", expiry)
        del b[t(expiry)]["open"]
        b[t(expiry+1)] = dict(open=".5")
        withhold("unavailable sale", b, fee, hold)
        for i in (hold,expiry):
            b = bars()
            b[t(i)] = dict(open=".05", low=".04", close=".07")
            withhold("ineligible sale", b, fee, hold)
        for i in (-1,1):
            b = bars()
            del b[t(i)]
            withhold("no debit before purchase", b, fee, hold, paid=False)
        b = bars()
        b[t(hold)]["close"] = D("NaN")
        withhold("malformed final mark", b, fee, hold)

        # Earlier price eligibility does not fix the opening lot.
        quarter = terms | {"step":".25"}
        b = bars(".4949")
        b[t(-1)]["close"] = D(".4990")
        units = 1 if fee else Q(5,4)
        sale("opening lot and fee", b, fee, hold, final, expiry, rule=quarter, q=units)
        b[t(hold)]["low"] = D(".40")
        sale("opening lot and fee", b, fee, hold, ".42109", hold, rule=quarter, q=units)
        b = bars()
        b[t(expiry)]["open"] = D(".5100")
        odd = terms | {"step":".125", "tick":".00025"}
        result = sale("odd tick", b, fee, hold, ".5100", expiry, rule=odd, q=Q(9,8))
        assert result["sell"] == D(".50925")
        exact = D(".4999995")+D(fee)/1_000_000
        sale("exact debit", bars(), fee, hold, final, expiry, budget=exact)
        assert evaluate(base, exact-D(".0000001"), terms, bars(), fee, hold) == ("close",None)
        counts["debit just above cap"] += 1
        sale("principal floor", bars(".4195"), fee, hold, final, expiry)
        assert evaluate(base, cap, terms, bars(".4194"), fee, hold) == ("close",None)
        counts["principal floor"] += 1
        b = bars()
        b[t(1)]["open"] = ".70"
        assert evaluate(base, cap, terms, b, fee, hold) == ("open",None)
        counts["opening refusal"] += 1
        for field in ("quote_min","min_funds"):
            sale("stress limit", bars(), fee, hold, final, expiry, rule=terms|{field:".4241"})
            assert evaluate(base, cap, terms|{field:".4241001"}, bars(), fee, hold)==("close",None)
            counts["stress limit"] += 1

def pricing(book, rule=terms):
    return api["Prices"]({("synthetic","SOL"):book}, {"SOL":rule})


def replay(prices, fee, holds, first=0, end=138):
    key = ("full" if first == 0 else "restart", "synthetic", fee)
    seq = {t(i): (("SOL", holds[i]) if i in holds else ("", 0)) for i in range(0,end,6)}
    return api["account"](t(first), t(end), key, seq, (D(8),D(8)), prices)


for fee in (0,200):
    for h in (24,72):
        assert not api["eligible"](base,t(h+1),h)
        assert api["eligible"](base,t(h+2),h)
        # Even a stop at entry cannot make a partial position admissible.
        b = bars()
        b[t(1)]["low"] = D(".1")
        row, sales, reviews, issue = replay(pricing(b), fee, {0:h}, end=h)
        assert not issue and not sales and row["cash"] == 8 and reviews[0]["status"] == "late"
        counts["full horizon required"] += 1

    # Identical source, symbol, time, charge and cap. Only duration changes.
    # An opposite later nomination cannot change the original commitment.
    for first in (24,72):
        b = bars()
        b[t(25)]["low"] = D(".4100")
        shared = pricing(b)
        for length in (first, 96-first, first, 96-first):
            row, sales, reviews, issue = replay(shared, fee, {0:length, 6:96-length, 24:96-length})
            assert not issue and len(sales) == 1 and reviews[1]["status"] == reviews[4]["status"] == "busy"
            raw, reason = (".5100","time") if length == 24 else (threshold,"stop")
            ref = expected(fee,".4990",raw,25,reason)
            assert all(sales[0][k] == v for k,v in ref.items())
            assert row["cash"] == 8 + ref["net"]
            counts["D+25 branch separation"] += 1

    # Five recent gap losses give a smaller free-cash cap on the sixth order.
    # Reusing identical terms is safe, while a fresh restart needs a larger lot.
    old = expected(fee, ".4990", ".1100", 6, "stop")
    remaining = 8 + 5*old["net"]
    assert remaining < Q("6.20") <= remaining - old["net"]
    for length in (24,72):
        holds = {i: (72 if i%24 == 0 else 24) for i in (0,12,24,36,48)}
        holds[60] = length
        for failure in ("", "last mark", "sale"):
            b = {t(i): dict(open=".50", low=".49", close=".50") for i in range(-1,138)}
            for d in range(0,60,12):
                b[t(d-1)]["close"] = ".4990"
                b[t(d+1)]["open"] = ".4990"
                b[t(d+6)] = dict(open=".11", low=".10", close=".11")
            b.update({k+60*3600:v for k,v in bars(".487").items()})
            if failure == "last mark":
                del b[t(60+length)]["close"]
            elif failure:
                del b[t(61+length)]["open"]
            shared = pricing(b, terms | {"step":".25"})
            for start in (0,60,0,60):
                summary, sales, reviews, issue = replay(shared, fee, holds, first=start)
                cash = remaining if start == 0 else Q(8)
                q = 1 if start == 0 else Q(5,4)
                last = ".51" if length==24 else ".54"
                ref = expected(fee,".487",last,length+1,"time",q)
                assert len(sales) == (5 if start==0 else 0) + int(not failure)
                if failure:
                    assert issue["debit"] == summary["outstanding_debit"] == ref["debit"]
                    assert summary["remaining_cash"] == cash-ref["debit"]
                    assert summary["unresolved"] == summary["missing"] == 1
                    assert summary["cash"] == summary["no_asset"] == summary["no_best"] == ""
                    counts["account retained debit"] += 1
                else:
                    assert not issue and summary["cash"] == cash+ref["net"]
                    assert sales[-1]["cap"] == min(cash/10,Q(".62"))
                    assert sales[-1]["units"] == q and sales[-1]["exit"] == stamp(61+length)
                    counts["account sized sale"] += 1

assert sha256(code.read_bytes()).hexdigest() == pin
for k, n in counts.items():
    print(k, n)
print("Synthetic cases passed", sum(counts.values()))
