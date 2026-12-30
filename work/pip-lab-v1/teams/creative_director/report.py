"""Make and verify the operator handoff using only local research files."""
import csv
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote, urlsplit

root = Path(__file__).resolve().parent
assert sys.version_info[:2] == (3, 12)

def read(name):
    return json.loads((root / name).read_text(encoding="utf-8-sig"))

def digest(name):
    return hashlib.sha256((root / name).read_bytes()).hexdigest()

def save(name, value):
    content = json.dumps(value, indent=2, ensure_ascii=False) + "\n"
    p = root / name
    if p.exists():
        assert p.read_text(encoding="utf-8") == content, "New version needs new receipt"
    else:
        p.write_text(content, encoding="utf-8")

for f in ("compare.py", "handoff/buyout.py", "worksheet/pairs.py"):
    subprocess.run([sys.executable, "-B", str(root / f)], check=True, capture_output=True)
ui = json.loads(subprocess.check_output(["node", str(root / "worksheet/verify.js")], text=True))
assert len(ui["checks"]) == 16
checks = read("independent/Receipt.json")
assert not checks["discrepancies"] and checks["business_fields_and_hashes"] == 3392
for name, expected in checks["sha256"].items():
    assert digest(name) == expected, name
data = read("Cashflows.json")
alt = read("independent/Alternatives.json")
other = read("independent/Independent.json")
rank = ["recovery", "earnin", "license", "tenders", "market", "royalty"]
owners = ["invoice_recovery", "dormant_assets", "research_license", "tender_signals", "marketplace", "royalty"]
brief = {"id":"PIP-269", "as_of_utc":"2026-12-29", "status":"Research only. No verified demand, payments or investment income.",
         "lead":"creative_director", "reviewer":"critic", "idea_owners":dict(zip(rank,owners)), "contributors":8,
         "ordered_next_tests":rank, "actual_buyers":0, "actual_payments":0, "actual_trades":0, "external_actions":0,
         "target_month_usd":4000, "year_one_target":48000, "wage_usd":40, "months":16, "independent_business_checks":3392,
         "investment_budget_comparison_usd":40000, "investment_study_only":"royalty", "business_cases":{},
         "reconciled_file":"independent/Receipt.json", "decisions":"README.md", "critique":"independent/Review.md",
         "scope":"Separate alternatives in USD before tax and currency effects. Never sum modeled receipts."}
for name in rank[:-1]:
    case = data["cases"][name]
    assert not case["base"]["year1_target"] and not case["base"]["target16"]
    assert not case["base"]["fully_costed_fits_8"] and not other[name]["integer"]["count_target"]
    assert all(len(case[s]["months"]) == 16 for s in ("base","stress","zero"))
    assert case["scale"]["required_active"] == other[name]["limits"]["required_setup12"]
    brief["business_cases"][name] = dict(label=read(name+"/Model.json")["label"],evidence=name+"/README.md",
           base={k:v for k,v in case["base"].items() if k!="months"}, target=case["scale"],
           stress_year1_net=case["stress"]["year1_net"], no_demand_year1_net=case["zero"]["year1_net"],
           fixed_effort_90d_no_wins_cost=other[name]["limits"]["zero_wins90_economic_cost"],
           whole_unit_stress_year1_net=other[name]["integer"]["y1"])
assert [n for n,c in data["cases"].items() if c["base"]["hit_months"]] == ["earnin"]
rec = read("recovery/service_join/Results.json")
assert len(rec["results"]) == 17 and sum(r["revised_decision"]=="review" for r in rec["results"])==3
assert not sum(r["fee_claimed"] for r in rec["results"])
tend = read("tenders/Results.json")
assert len(tend["records"]) == 11 and not tend["planning_candidates"]
pairs = read("worksheet/PairResults.json")
assert pairs["false_clear_provided"] == 4 and pairs["false_clear_independent"] == 0
with (root/"worksheet/Trials.csv").open(encoding="utf-8",newline="") as f:
    trial = list(csv.DictReader(f))
assert len(trial)==20 and all(row["notes"]=="" and row["complete"]=="" for row in trial)
assert all(sum(row["first_method"]==method and row["first_file"]==file for row in trial)==5
           for file in ("X","Y") for method in ("assisted","manual"))
assert len(read("license/challenge/Results.json"))==13 and not any(x["difference"] for x in read("license/challenge/Results.json"))
assert alt["royalties"]["months"] == 982
brief.update(royalty=alt["royalties"], one_time_payment=alt["single_payment"], finite_control=alt["three_month_limit"],
             recovery_revised_at_capacity=rec["monthly_net_mature_at_capacity"], recovery_required_usd_per_mature_batch=round((48000+38980)/(100*.1125),2),
             vendor_nonpayment_late=other["earnin"]["nonpayment"]["later_avg"],
             scripted_editorial_check={k:v for k,v in pairs.items() if k!="hashes"},
             tools=["worksheet/Desk.html","worksheet/Protocol.md","recovery/TrialCard.md","earnin/Screen.md","market/Preview.html","tenders/Sample.md"],
             followups=["Verify cash recovery above ordinary checks before developing a service.",
                        "Test the end of causal attribution when a vendor adopts a change.",
                        "Retain an independent original and measure source preparation against the free checklist."])
save("Summary.json", brief)
local, public = [], set()
for p in root.rglob("*"):
    if p.suffix.lower() not in (".md", ".html"):
        continue
    body = p.read_text(encoding="utf-8-sig")
    for raw in re.findall(r'\]\(([^)]+)\)|href="([^"]+)"',body):
        ref = raw[0] or raw[1]
        link = urlsplit(ref)
        if link.scheme in ("https", "http"):
            public.add(ref.split("#")[0])
        elif link.path:
            dest = (p.parent / unquote(link.path)).resolve()
            assert dest.is_file() and dest.is_relative_to(root), (p.name, ref)
            local.append(ref)
files = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and p!=root/"Verification.json")
results = {"status":"passed", "local_links":len(local), "distinct_external_links_in_docs":len(public),
           "external_scope":"Link count only. Research observations and spot checks are in the six reports and independent review.",
           "worksheet":ui, "python":sys.version.split()[0], "verified_review_hashes":len(checks["sha256"]),
           "sha256":{f:digest(f) for f in files}}
save("Verification.json",results)
print("Verified",len(files),"files,",len(local),"local links,",len(ui["checks"]),"form checks,",len(checks["sha256"]),"independent hashes.")
