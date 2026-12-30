"""Reconcile the PIP-270 studies without adding different years or reusing capital."""
from pathlib import Path
from hashlib import sha256
import json, re, sys
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent
cases = ["rights", "annuity", "odd_lots", "wind_down", "event_cash", "insurance"]
inputs = {k: json.loads((ROOT/k/"Summary.json").read_text(encoding="utf-8")) for k in cases}
tv = inputs["rights"]["results"]["tv_film"]["base"]
annuity = [r for r in inputs["annuity"]["test"] if r["net_hurdle_pct"] == 4]
tender = inputs["odd_lots"]["scenarios"]
liquid = inputs["wind_down"]["cases"]
event = inputs["event_cash"]
fund = inputs["insurance"]
assert len(annuity)==3 and annuity[1]["decline_pct"] == 5
assert inputs["rights"]["account"] == float(inputs["odd_lots"]["opening_cash"]) == 40000
assert event["starting_usd"] == liquid["usd"]["starting_cash"] == fund["initial_usd"] == 40000
assert tv["entry"] == inputs["annuity"]["all_in"]
assert all(float(tender[k]["cash_change_hold_only"]) < 0 for k in
           ["priority_high_fee","hold_or_missed_election","regular_48_delayed","regular_49_delayed"])
assert event["warning"]["base"]["total_after_reserve"] < 0
assert fund["reinvesting"]["first_twelve"]["changes_4000"] == 0
assert all(v["npv"] < 0 for v in annuity[1:])
assert liquid["conversion_only"]["gain_after_reserve"] < 0

data = {
    "task":"PIP-270","date_utc":"2026-12-29","currency":"USD",
    "status":"Retrospective evidence only. No repeatable $4,000 monthly gain demonstrated.",
    "lead":"creative_investing", "specialists":["rights","odd_lots","event_cash","wind_down"],
    "critic":"independent", "contributing_people_or_agents":6, "mechanisms":5,
    "live_orders":0, "confirmed_investor_settlements":0, "qualified":0,
    "eligibility_verified":False,"access_or_funding_authorized":False,
    "hypothetical_account_usd":40000,"pilot_usd":8,
    "retained_target_month12":88000,"retained_target_month16":104000,
    "withdrawal_target_per_month_preserving_principal":4000,
    "rule":"Alternative uses of one account. Durations and expenses differ. No additive return.",
    "rights":{"catalogs":2,"tv_entry":tv["entry"],"four_year_recovery_test":tv["selected_years_proxy"],
              "flat_ten_year_surplus":tv["scenarios"]["flat"]["profit_10y"],
              "npv_at_4pct_flat":annuity[0]["npv"],"npv_at_4pct_5pct_decline":annuity[1]["npv"],
              "decline_zero_npv_purchase_price":annuity[1]["zero_npv_price"]},
    "odd_lots":{"priced_events":1,"treatment":"30% gross withheld before further taxes or refunds",
                "entry_99":float(tender["priority"]["opening_cash_debit"]),
                "cash_gain":float(tender["priority"]["cash_change_hold_only"]),
                "with_38_fee":float(tender["priority_high_fee"]["cash_change_hold_only"]),
                "required_events_month_year":tender["priority"]["copies_for_month_year_hold_only"],
                "pilot_entry":float(tender["pilot"]["opening_cash_debit"]),
                "pilot_if_no_processing_fee":float(tender["pilot"]["cash_change_hold_only"])},
    "wind_down":{"cases":1,"days":inputs["wind_down"]["inputs"]["days"],
                 "gain":liquid["usd"]["gain_after_reserve"],
                 "with_50bps_fx_each_way":liquid["conversion_only"]["gain_after_reserve"]},
    "event_cash":{"unique_acquisitions":2,"position_limit":event["announcement"]["base"]["cap_per_case"],
                  "baseline_gain_if_sold":event["announcement"]["base"]["total_after_reserve"],
                  "warning_gain_if_sold":event["warning"]["base"]["total_after_reserve"],
                  "loss_exit_if_no_sale":event["warning"]["base"]["no_sale"]},
    "insurance":{"one_fund":True,"first_year_static":fund["first_year_static"],
                 "first_year_reinvest":fund["reinvesting"]["first_twelve"],
                 "month16_reinvest":fund["reinvesting"]["sixteen_month_value"],
                 "next_eight_reinvest":fund["reinvesting"]["next_eight"],
                 "partial_december_reinvest":fund["reinvesting"]["partial_december"],
                 "first_year_reinvest_higher_cost":fund["higher_cost_reinvesting"]["first_twelve"]},
    "review":"independent/Review.md",
    "next_test":"Freeze a complete cohort of temporary royalty rights. Count missing resale histories and test concentration against after-cost expiry value without selecting only relistings.",
    "hashes":{p:sha256((ROOT/p).read_bytes()).hexdigest()
              for p in ["Scope.md","collect.py",*[k+"/Summary.json" for k in cases]]}}
rendered = json.dumps(data, indent=2, ensure_ascii=False)+"\n"
target=ROOT/"Summary.json"
if "--check" in sys.argv:
    assert target.read_text(encoding="utf-8")==rendered
    links=0
    for md in ROOT.rglob("*.md"):
        for path in re.findall(r"\]\(([^)]+)\)", md.read_text(encoding="utf-8")):
            if path.startswith(("https://","http://","#")):
                continue
            assert (md.parent/unquote(path.split("#")[0])).exists(), (md,path)
            links+=1
    print("Local links verified",links)
else:
    target.write_text(rendered, encoding="utf-8", newline="\n")
print("PIP-270 summaries reconciled")
