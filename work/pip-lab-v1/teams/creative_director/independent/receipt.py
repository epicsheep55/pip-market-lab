"""Write the independent local evidence manifest after all calculations."""
from check import HERE, BASE, NAMES, digest, read, norm
from pathlib import Path
import re
import sys
import json

assert sys.version_info[:2]==(3,12)
checks=read(HERE/"Reconciliation.json")
extras=read(HERE/"Alternatives.json")
paths=read(HERE/"Independent.json")
assert not checks["issues"] and checks["lead_path_sha256"]==digest(BASE/"Cashflows.json")
assert extras["royalties"]["checksums"]["Monthly.csv"]==digest(BASE/"royalty/Monthly.csv")
assert extras["royalties"]["checksums"]["Summary.json"]==digest(BASE/"royalty/Summary.json")
for key,path in {"single_payment":"handoff/Results.json","three_month_limit":"earnin/short_window/Results.json",
                 "royalty_growth":"royalty/Growth.json"}.items():
    assert extras[key]["source_sha256"]==digest(BASE/path)
for name in NAMES:
    assert paths[name]["input_sha256"]==digest(BASE/name/"Model.json")
    assert paths[name]["base"]["y1"] < 48000
    assert paths[name]["base"]["total"] < 64000
    assert paths[name]["integer"]["count_target"]==0
links=re.findall(r"\]\(([^)]+)\)",(HERE/"Review.md").read_text(encoding="utf-8"))
local=[s for s in links if not s.startswith("https://")]
for link in local:
    assert link=="Receipt.json" or (HERE/link).is_file(),link
documents=[p for p in HERE.iterdir() if p.is_file() and p.name!="Receipt.json"]
sources=[BASE/"Cashflows.json",*(BASE/n/"Model.json" for n in NAMES),
         BASE/"handoff/Results.json",BASE/"earnin/short_window/Results.json",
         BASE/"royalty/Summary.json",BASE/"royalty/Growth.json",BASE/"royalty/Monthly.csv",
         BASE/"recovery/TrialCard.md",BASE/"tenders/Notices.json"]
summary=dict(task="PIP-269",reviewed_date_utc="2026-12-29",role="critic",python=sys.version.split()[0],
             decision="arithmetic matched, no commercial or investment validation",
             business_fields_and_hashes=checks["fields_checked"],discrepancies=checks["issues"],
             input_models=len(paths),royalty_months=extras["royalties"]["months"],
             commercial_hypotheses_with_year1_target_at_base=0, observed_customers=0, actual_trades=0,
             public_source_links=len(links)-len(local),local_links=len(local),
             sha256={p.relative_to(BASE).as_posix():digest(p) for p in sorted(documents+sources)})
(HERE/"Receipt.json").write_text(json.dumps(norm(summary),indent=2)+"\n",encoding="utf-8")
print("Verified",checks["fields_checked"],"fields and hashes,",extras["royalties"]["months"],"royalty months,",len(local),"local links.")
