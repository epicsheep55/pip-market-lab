"""Python 3.12 -B -I -S test_pair.py. Invented data, zero unseen observations."""
from decimal import Decimal as D
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pair as p
sys.path.pop(0)


def fixture():
    bars = {}
    for symbol in p.v.TICKERS:
        cents = [50 + i * 49 // 167 if symbol == "SOL" else 200 + int(i >= 162)
                 for i in range(168)]
        bars[symbol] = [(i*p.H,D(c)/100) for i,c in enumerate(cents)]
    prior = dict(id=p.SLOT, source=p.SOURCE, decision=p.REVIEW, bars=bars)
    common = dict(id=p.SLOT, source=p.SOURCE, pair="SOL-USDT")
    def quote(side, due, px, fee):
        return dict(**common, side=side, stamp=due, received=due+1, units=D(".61"),
                    available=D(".68"), price=D(px), fee=D(fee), complete=True)
    return dict(prior=prior, buy=quote("ask",p.ENTRY,".99",".00061"),
                held=dict(**common, lows=[(p.ENTRY+i*p.H,D(".96")) for i in range(24)]),
                sale=quote("bid",p.EXIT,"1.02",".0006161"))


if __name__ == "__main__":
    assert __debug__
    # The trusted copy stays separate from the attempt under review.
    commitment = p.seal(fixture()["prior"])
    accepted = ("fixture only",D(".61061"),D(".6154839"))
    unresolved = ("unresolved",accepted[1],None)
    denied = ("rejected",None,None)
    used = set()
    assert p.check(fixture(),commitment,used) == accepted
    assert p.check(fixture(),commitment,used) == denied
    losing = fixture()
    losing["sale"].update(price=D(".99"),fee=D(".0005978"))
    assert p.check(losing,commitment,set()) == ("fixture only",accepted[1],D(".5972022"))
    cases = 3
    for case in ("flat","one jump","future","absent"):
        row = fixture()
        bars = row["prior"]["bars"]
        if case == "flat":
            for symbol in bars:
                bars[symbol] = [(j*p.H,D("1")) for j in range(168)]
        elif case == "one jump":
            bars["SOL"] = [(j*p.H,D(".5") if j < 167 else D(".99")) for j in range(168)]
        elif case == "future":
            bars["SOL"][-1] = (p.REVIEW,D(".99"))
        else:
            del bars["ETH"]
        try:
            p.seal(row["prior"])
        except ValueError:
            cases += 1
        else:
            raise AssertionError(case)
    for stage, changes in {
        "prior":[("id","other"), ("source","other"), ("decision",p.REVIEW+1)],
        "buy":[("price",D(".991")), ("units",D(".62")), ("available",D(".60")),
               ("side","bid"),("fee",D(".000609")), ("complete",False), ("stamp",p.ENTRY-1)],
        "sale":[("pair","SOL-USDC"), ("units",D(".60")), ("complete",False),
                ("source","other"), ("available",D(".60")), ("fee",D(".00061")),
                ("received",p.EXIT+3),("price",D("NaN")), ("stamp",p.EXIT+1)]
    }.items():
        for k,v in changes:
            row = fixture()
            row[stage][k] = v
            assert p.check(row,commitment,set()) == (unresolved if stage == "sale" else denied), (stage,k)
            cases += 1
    for key in ("prior","buy","held","sale"):
        row = fixture()
        del row[key]
        used = set()
        assert p.check(row,commitment,used) == (unresolved if key in ("held","sale") else denied)
        cases += 1
        if key != "prior":
            assert p.check(fixture(),commitment,used) == denied
            cases += 1
    print(cases,"synthetic checks passed. Unseen round trips 0.")
