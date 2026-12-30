"""Second algorithm, same author. Decimal arithmetic and monotone integer search."""
import hashlib
import json
from decimal import Decimal as D
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent

def highest(stop, accepted):
    low, high = -1, stop + 1
    while high - low > 1:
        guess = (low+high)//2
        if accepted(guess):
            low = guess
        else:
            high = guess
    return None if low < 0 else low

def test(amount, minimum, cap, fee, rent, cash):
    cost = D(fee) * D("0.000000060")
    lock = D(rent) * D("0.000000060")
    paid = amount + cost + lock
    recovered = minimum - cost - cost
    worst = min(amount * D(".97"), minimum) - cost
    return (paid <= cap and worst > D(".85") * paid
            and recovered >= amount * D(".95")
            and (not cash or recovered - lock >= amount))

def verify():
    doc = json.loads((ROOT / "Frontier.json").read_bytes())
    assert [r["input"] for r in doc["rows"]] == [400000,500000,600000,800000]
    assert [doc[k] for k in ("actual_fee","actual_profit","actual_rent")] == [None]*3
    assert doc["authority"] is False and doc["new_market_observations"] == 0
    count = 0
    for row in doc["rows"]:
        p = row["input"]
        amount = p / D(10**6)
        for method, bps in (("Order",74), ("Build",75)):
            saved = row["methods"][method]
            def keep(q):
                return q - q*bps//10000
            assert saved["flat_lot"] == keep(p)
            for case, output in (("flat",keep(keep(p))), ("static_upper",keep(p)),
                                ("two_band_upper",keep(int(D(p)*D("1.03")**2)))):
                item = saved[case]
                assert item["gross_minimum"] == output
                v = output / D(10**6)
                for profile, cap in (("research",D(".62")),("balance",D(".80"))):
                    limits = item["frontiers"][profile]
                    for cash in (False,True):
                        check = lambda f,r: test(amount, v, cap, f, r, cash)
                        expected = highest(5_000_000, lambda r: check(50_000,r))
                        key = "rent_max_" + ("with_cash_" if cash else "") + "at_ceiling_lamports"
                        assert limits[key] == expected
                        count += 1
                        for j, pair in enumerate(limits["equal_fee_max_by_rent_lamports"]):
                            assert pair["rent"] == j*754_475
                            expected = highest(50_000, lambda f: check(f,j*754_475))
                            assert pair["guards_and_cash" if cash else "guards"] == expected
                            count += 1
    assert count == 384
    assert highest(754475, lambda r: test(D(".5"),D(".526525"),D(".62"),50000,r,True)) == 342083
    # A one-micro-USDC lower gross minimum fails the original recovery test.
    assert D(".481")-D(".003")*2 == D(".5")*D(".95") > D(".480999")-D(".003")*2
    # Exactly 85% must fail. At $0.51, a zero-fee $0.072 lock ties at the capped mark.
    assert D(".51")*D(".97") == D(".582")*D(".85")
    assert not test(D(".51"),D(".51"),D(".62"),0,1_200_000,False)
    assert test(D(".51"),D(".51"),D(".62"),0,1_199_999,False)
    for file in ("Plan.md", "Review.md"):
        for target in re.findall(r"\]\(([^)]+)\)", (ROOT/file).read_text("utf-8")):
            assert (ROOT / target.split("#",1)[0]).is_file(), target
    print("Decimal search matched", count, "cutoffs. Recovery tie, opening tie and links checked.")
    print("Result SHA-256", hashlib.sha256((ROOT/"Frontier.json").read_bytes()).hexdigest())

if __name__ == "__main__":
    if sys.version_info[:2] != (3,12) or not __debug__:
        raise SystemExit("Use Python 3.12 without optimization")
    verify()
