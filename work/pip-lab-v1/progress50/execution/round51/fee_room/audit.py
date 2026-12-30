"""PIP-402. Archived quantity fields and invented identity edits only."""
from collections import Counter
from decimal import Decimal, localcontext
from hashlib import sha256
from pathlib import Path
import csv
import io
import json


def _archive():
    base = Path(__file__).resolve().parents[3]
    raw = (base / "ideas/round47/Sales.csv").read_bytes()
    assert sha256(raw).hexdigest() == "6a93d440fd03e8d3fd3bf6f33364e21eee71f606098c48547873193111ba87f7"
    rows = csv.DictReader(io.StringIO(raw.decode("ascii")))
    assert not {"quote", "quote_decimals", "fx", "conversion_rate"} & set(rows.fieldnames)
    principal, debit = [], []
    with localcontext(prec=80):
        for row in rows:
            p = Decimal(row["units"]) * Decimal(row["buy"])
            d = Decimal(row["debit"])
            assert Decimal(".42") <= p < d <= Decimal(row["cap"]) <= Decimal(".62")
            principal.append(p)
            debit.append(d)
    target = Decimal(".50")
    assert len(principal) == 678 and min(principal) == Decimal(".48590")
    assert max(principal) == Decimal(".619380580")
    assert sum(p < target for p in principal) == 4 and sum(p > target for p in principal) == 674
    assert principal.count(target) == debit.count(target) == 0
    return dict(overlapping_records=len(principal), below_half=4, above_half=674,
                exact_half_principal=0, exact_half_debit=0, recorded_fx=False,
                principal_min=str(min(principal)), principal_max=str(max(principal)))


def check(fixture, compare):
    counts = Counter()
    sections = ("signal", "market", "buy", "sale")

    def verify(p, kind, match=False):
        result = compare(p)
        assert result["fictional_match"] is match, kind
        assert type(result["reasons"]) is list and bool(result["reasons"]) == (not match)
        assert result["trusted"] is result["live_authority"] is False
        assert result["verified_trades"] == result["official_credit"] == 0
        counts[kind] += 1

    verify(fixture(), "controls", True)
    p = fixture()
    p["signal"]["ticker"] = "USDT"
    p["market"]["price"] = "0.500000"
    verify(p, "controls", True)
    for key, scopes, variants in (
        ("quote", sections, ("USDT", "USD", "USDC.e", "USD Coin", "usdc", "USDC ",
                             "\u0423SDC", "USDC\u200b", "", None, False, 1)),
        ("quote_decimals", sections[:2], (0, 2, 5, 7, 9, 6.0, "6", True, None)),
    ):
        for side in scopes:
            p = fixture()
            del p[side][key]
            verify(p, "omissions")
            for value in variants:
                p = fixture()
                p[side][key] = value
                verify(p, "single")
        for value in variants:
            p = fixture()
            for side in scopes:
                p[side][key] = value
            assert p["signal"]["price"] == p["market"]["price"] == "0.50"
            verify(p, "coherent")
    # Same displayed half-unit, different decimal convention, no inferred conversion.
    for quote in ("USDC", "USDT"):
        p = fixture()
        for side in sections:
            p[side]["quote"] = quote
        for side in sections[:2]:
            p[side].update(quote_decimals=9, principal=500000000)
        p["buy"]["input_raw"] *= 1000
        for field in ("output_raw", "minimum_raw"):
            p["sale"][field] *= 1000
        verify(p, "rescaled")
    assert counts == {"controls": 2, "omissions": 6, "single": 66, "coherent": 21, "rescaled": 2}
    return dict(cases=sum(counts.values()), types=dict(counts), held=95, official_credit=0,
                archive=_archive())


if __name__ == "__main__":
    print(json.dumps(_archive(), sort_keys=True))
