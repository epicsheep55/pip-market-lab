"""Retain the exact-digit comparison and also verify the specified payment cents."""
import json
import sys
from decimal import Decimal as D
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from history import rows, ROOT, write, sha
from compare import compare, THEIRS, KEYS
from verifier import index


def verify():
    result = {name:compare(name) for name in ["Months","Cohorts"]}
    assert not result["Months"]["disagreements"]
    assert result["Cohorts"]["disagreements"] == {"paid":16, "paid12_active":26}
    old = write("Unrounded.json", dict(original=sha(ROOT/"compare.py"), tables=result))
    own = index(rows(ROOT/"Cohorts.csv"), KEYS)
    other = index(rows(THEIRS/"Cohorts.csv"), KEYS)
    assert set(own) == set(other)
    exact, empty, residuals = 0, 0, []
    for key in own:
        for name in ("paid","paid12_active"):
            a, b = own[key][name], other[key][name]
            if not a or not b:
                assert a == b
                empty += 1
                continue
            x, y = D(a), D(b)
            assert x == x.quantize(D(".01")) == y.quantize(D(".01"))
            assert abs(x-y) < D("0.00001")
            exact += 1
            if x != y:
                residuals.append(dict(zip(KEYS,key,strict=True)) |
                    dict(field=name, independent=x, lead=y, absolute_difference=abs(x-y)))
    assert len(residuals) == 42
    out = dict(months=result["Months"]["comparisons"], cohorts=result["Cohorts"]["comparisons"],
        missing_same=empty, aggregates_same_cents=exact, residuals=len(residuals),
        largest_residual=str(max(r["absolute_difference"] for r in residuals)), raw=old,
        rows=write("Residuals.csv", residuals), cents=sha(ROOT/"cents.py"),
        more=sha(ROOT/"Supplement.json"))
    print(write("Match.json", out), out)


if __name__=="__main__":
    assert __debug__ and sys.version_info[:2]==(3,12)
    verify()
