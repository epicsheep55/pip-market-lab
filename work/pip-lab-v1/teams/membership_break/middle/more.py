"""Add two annual total-return comparisons and a separately flagged bank case to the original ten."""
from pathlib import Path
import runpy
import json
import sys
from decimal import Decimal as D
from itertools import product

HERE = Path(__file__).resolve().parent
v = runpy.run_path(str(HERE / 'check.py'))
rows, rank, pct, digest = (v[x] for x in ('rows', 'rank', 'percentage', 'digest'))
choices = {r["ticker"]: D(r["adjusted_pct"]) for r in rows(v["LEADERS"])
           if r["signal"] == "2021-12-31" and r["original_rank"]}
extra = [r for r in v["data"] if r["signal_year"] == "2021"]
added = HERE / "LaterChecks.csv"
more = rows(added)
assert {r["ticker"] for r in more} == {"MRNA", "FTNT", "SBNY"}
out = {}
for case, additions in (("issuer_tsr",more[:2]), ("include_unclear_bank_table",more)):
    bounds = {}
    for r in extra + additions:
        s = r["ticker"]
        assert s not in v["universe"] and s not in bounds
        assert r["roster_first_observed"] <= "2021-12-31" < (r["roster_first_out"] or "9999-12-31")
        assert r["document_date"] > "2022-01-03"
        base, end, h0, h1 = (D(r[k]) for k in ("tsr_base", "tsr_end", "base_half_unit", "end_half_unit"))
        bounds[s] = pct(end-h1, base+h0), pct(end,base), pct(end+h1,base-h0)
    merged = rank(choices | {k: w[1] for k,w in bounds.items()})
    corners = [rank(choices | dict(zip(bounds, vals, strict=True)))
               for vals in product(*[(b[0],b[-1]) for b in bounds.values()])]
    assert all(set(chosen) == set(merged) for chosen in corners)
    names_lost = [ticker for ticker in rank(choices) if ticker not in merged]
    out[case] = dict(conditional_2021=merged, lost_from_2021=names_lost, rounding_cases=len(corners),
                     combined_displacements_2020_to_2023=sum(len(item["conditional_displaced"]) for yr,item in v["results"].items() if yr != "2021")+len(names_lost),
                     pct_low_mid_high={k:[round(float(x),6) for x in w] for k,w in bounds.items()})
assert "SBNY" not in out["issuer_tsr"]["conditional_2021"]
assert out["issuer_tsr"]["combined_displacements_2020_to_2023"] == 10
assert out["include_unclear_bank_table"]["combined_displacements_2020_to_2023"] == 11
out["sha256"] = {p.name:digest(p) for p in (added, Path(__file__), HERE / "RankCheck.json")}
out["scope"] = "Retrospective. Zero outsiders verified on every daily session. No portfolio replay."
(HERE / "LaterCheck.json").write_text(json.dumps(out,indent=2)+"\n",encoding="utf-8",newline="\n")
print(out["issuer_tsr"]["conditional_2021"], out["include_unclear_bank_table"]["conditional_2021"])
