"""Verify fresh replay and show why a rounded yield cannot be a restart test."""
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent


def verify():
    for name, digest in (
        ("funding.py", "1e0039e3a63b84b791335810831e5df36a512cb0383257a0deac658c40e56b3f"),
        ("Funding.json", "7bd7eff4b687ad6cd0835f7f6f8b3f8a723ae277038a0a2a9afa83351e607a52"),
    ):
        if sha256((HERE/name).read_bytes()).hexdigest() != digest:
            raise ValueError(name)
    proxy = runpy.run_path(str(HERE/"funding.py"))
    replay = proxy["verify"]()
    if replay != json.loads((HERE/"Funding.json").read_bytes()):
        raise ValueError("drift")
    show = proxy["show"]
    rows = []
    for case in replay["cases"]:
        if case["first_stop"] is None:
            continue
        core = F(case["guard"]["core"])
        for target in (25, 100):
            exact = F(case["hurdles"][str(target)]["exact_pct"])
            if core*exact != 100*target:
                raise ValueError("threshold")
            step = F(1, 10000)
            low = exact // step * step
            high = low+step
            # Dollars times percentage points gives cents. Floor only the result.
            cents = [rate*core//1 for rate in (low,high)]
            if cents != [100*target-1,100*target]:
                raise ValueError("adjacent quotes")
            rows.append({"cost":case["cost"], "target_usd":target,
                         "lower_pct":show(low,4), "sufficient_pct":show(high,4),
                         "cents":cents, "at_nearest_rate_cents":round(exact,4)*core//1})
    if len(rows) != 4 or sum(r["at_nearest_rate_cents"]<100*r["target_usd"] for r in rows) != 3:
        raise ValueError("rounding witnesses")
    return {"examples":rows, "research_only":True, "orders":0,
            "prior_rows_checked":replay["monthly_rows_checked"]}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
