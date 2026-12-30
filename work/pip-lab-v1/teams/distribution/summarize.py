"""Validate local research artifacts and build the operator summary. No external calls."""
import csv
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from hashlib import sha256
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent


def data(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def table(name):
    with (ROOT/name).open(encoding="utf-8", newline="") as inp:
        return list(csv.DictReader(inp))


def digest(name):
    return sha256((ROOT/name).read_bytes()).hexdigest()


class Exercise(HTMLParser):
    """Check native details interactions and the data actually displayed."""
    def __init__(self):
        super().__init__()
        self.stack = []
        self.tables = []
        self.answers = 0
        self.reveals = 0
        self.in_cell = False

    def handle_starttag(self, tag, attrs):
        assert tag not in {"form", "script", "iframe", "link", "a", "object", "embed", "img"}
        assert all(not k.startswith("on") and k not in ("src", "href") for k,v in attrs)
        if tag == "details":
            self.answers += 1
        if tag == "summary":
            assert self.stack[-1] == "details"
            self.reveals += 1
        if tag == "table":
            assert "aria-label" in dict(attrs)
            self.tables.append([])
        if tag == "tr":
            self.tables[-1].append([])
        if tag in ("th", "td"):
            self.tables[-1][-1].append("")
            self.in_cell = True
        if tag not in {"meta", "br", "hr"}:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        assert self.stack.pop() == tag, tag
        if tag in ("th","td"):
            self.in_cell = False

    def handle_data(self, text):
        if self.in_cell:
            self.tables[-1][-1][-1] += text.strip()


def exercise_check():
    page = (ROOT/"trial/Trial.html").read_text(encoding="utf-8")
    assert "url(" not in page and "@import" not in page and "http" not in page
    parser = Exercise()
    parser.feed(page)
    parser.close()
    assert parser.answers == parser.reveals == 3
    assert not parser.stack and len(parser.tables) == 3
    fixtures = data("trial/Cases.json")
    pair = [fixtures[i-1]["inputs"] for i in (3,7)]
    assert pair[0]["old"] == pair[1]["old"] and pair[0]["movements"] == pair[1]["movements"]
    assert parser.tables[0][1:] == [[x["sku"],x["option"].split()[-1],pair[0]["bridge"][x["id"]],
                                     str(x["on_hand"])] for x in pair[0]["old"][:2]]
    for i, sample in enumerate(pair):
        subset = sample["new"][:2]
        assert all(row["location"] == "North" for row in subset)
        assert parser.tables[i+1][1:3] == [[x["sku"],x["id"],str(x["on_hand"])] for x in subset]
        total = sum(x["on_hand"] for x in subset)
        assert total == 17 and parser.tables[i+1][3] == ["Total",str(total)]
        assert sum(x["on_hand"] for x in sample["new"] if x["location"]=="North") == 22
    assert [(x["minute"],x["id"],x["change"]) for x in pair[0]["movements"]] == [(605,"a",-3),(615,"b",2)]
    assert all(x in page for x in ("10:05","10:15","−3 units","+2 units","Hold both.","Investigate both rows."))
    return {"local_only": True, "native_reveals": 3, "fixture_tables_matched": 3,
            "interaction_scope":"Static structure and values checked. No browser session or human exercise timed."}


def main():
    local_links, external = 0, set()
    for p in ROOT.rglob("*.md"):
        for link in re.findall(r"\[[^]]+\]\(([^)]+)\)",p.read_text(encoding="utf-8")):
            if link.startswith("https://"):
                external.add(link)
                continue
            path = (p.parent / unquote(link.split("#")[0])).resolve()
            assert path.is_relative_to(ROOT)
            assert path.is_file() or path == ROOT/"Summary.json", str(path)
            local_links += 1
    for entry, folder, key in (("Receipt.json",ROOT,"sha256"),("Exchange.json",ROOT,"sha256"),
                               ("trial/Receipt.json",ROOT/"trial",None),
                               ("partners/Terms.json",ROOT/"partners","sha256"),
                               ("independent/Addendum.json",ROOT,"fixed_inputs")):
        obj = data(entry)
        for name, h in (obj[key] if key else obj).items():
            assert sha256((folder/name).read_bytes()).hexdigest() == h, name
    first = data("independent/Comparison.json")
    more = data("independent/Addendum.json")
    assert digest("independent/addendum.py") == more["program_sha256"]
    assert first["lead_receipt_sha256"] == digest("Receipt.json")
    assert first["independent_receipt_sha256"] == digest("independent/Receipt.json")
    assert digest("independent/compare.py") == first["comparison_sha256"]
    assert first["mismatches"] == 0
    projects = data("orders/evidence.json")
    assert digest("orders/Plan.md")==projects["plan_sha256"]
    records = [x for x in projects["records"] if x["eligible"]]
    assert len(records)==14 and all(x["explicit_paid_amount"] is None for x in records)
    assert len({x["project_id"] for x in records}) == len(records)
    assert len(table("contests/Briefs.csv"))==more["listings"]["distinct_briefs"]
    assert all(x["exact_scope"]=="no" for x in table("contests/Briefs.csv"))
    assert data("trial/Outcomes.json")["summary"]==more["trial"]["summary"]
    periods = table("Periods.csv")
    scenario_counts = {c:sum(x["case"]==c and x["last"]=="12" for x in periods)
                       for c in sorted({row["case"] for row in periods})}
    assert sum(scenario_counts.values())==54
    baselines = []
    for row in periods:
        if row["case"]!="base" or row["last"]!="12":
            continue
        terms = dict(channel=row["channel"], fee_usd=int(row["dollars"]))
        cohort = [x for x in periods if all(x[k]==row[k] for k in ("channel","dollars","case"))]
        for s in cohort:
            name = {(1,12):"year1",(13,16):"months13_to_16",(1,16):"through16"}[(int(s["first"]),int(s["last"]))]
            terms[name] = {k:int(s[k]) for k in ("attempts","wins","failed","settled_units","pending_units",
                    "owner_cents","hours","failed_minutes","surplus_cents","pending_cents","surplus_loss_months",
                    "surplus_worst_cents","surplus_goal_months")}
            terms[name]["mean_economic_usd"] = float(s["surplus_average_usd"])
        baselines.append(terms)
    assert len(baselines)==6
    reverses = [dict(channel=x["channel"], months=int(x["months"]),
                     gross_needed_at_base_wins_cents=int(x["required_price_cents"]),
                     wins_for_1500_each_month=int(x["selected_wins"]),
                     economic_cents=int(x["surplus_cents"]),
                     one_less_payment_per_cohort_cents=int(x["lose_one_cents"]))
                for x in table("Hurdles.csv") if x["dollars"]=="1500"]
    report = {
        "project":"PIP-278", "date_utc":"2026-12-29", "decision":"Research only. Retain exercise. No paid rollout.",
        "first_test":"trial/Trial.html", "main_report":"README.md", "review":"independent/Review.md",
        "independent_follow_up":"independent/Addendum.md",
        "contributors":["distribution","orders","partners","contests","critic"],
        "evidence":{"public_projects_eligible":len(records), **more["listings"],
                    "managed_channels_reviewed":4,
                    "pph_offer_searches":{"D2":{"inspected":8,"unfilled":0},"D3":{"inspected":6,"unfilled":6},
                                          "D4":{"inspected":8,"unfilled":0}},
                    "related_upload_example":{"displayed_sales":183,"displayed_reviews":124,
                     "window":"unknown","withdrawn_amount":None,"same_service_as_hypothesis":False,
                     "source":"https://www.peopleperhour.com/hourlie/upload-55-products-on-any-online-store/240436"},
                    "offer_display_currency_varied":True,"verified_paid_exact_scope":0,
                    "personal_bids":0,"actual_clients":0,"actual_external_spend_usd":0,
                    "actual_receipts_usd":0,"investment_gain_claimed_usd":0,
                    "newcomer_access_verified":False,"pilot_affordability_verified":False,
                    "collectibility_or_conversion_rate":None},
        "model_scope":"Conditional USD before tax and currency conversion. After-time income is earned surplus. No investment principal included.",
        "shared":{"hours_cap":80,"labor_usd_per_hour":40,"one_time_setup_hours":12,
                  "monthly_economic_target_usd":4000,"year1_target_usd":48000,"through16_target_usd":64000},
        "D1":{"case_counts":scenario_counts,"year1_owner_cash_passes":first["year1_cash_passes"],
              "year1_economic_passes":first["year1_economic_passes"],
              "through16_economic_passes":first["month16_economic_passes"],
              "base":baselines,"thresholds":reverses},
        "D2_to_D4":{"conditional_orders":more["prices"]["conditional_usd_examples"],
                    "read":"Market.md","invoice_currency_verified":False},
        "D5":{"constructed_cases":20,"control_summary":more["trial"]["summary"],
              "no_authority_for_release":True,"exercise_page":exercise_check()},
        "D6":{"actual_terms_assumed_for_eligible_projects":True,
              "scenario_rows":len(data("Exchange.json")["scenarios"]), **more["exchange"]},
        "partner_sensitivity":{"hypothetical_cases":more["partner_terms"]["unique_cases"],
                   "storetasker_150_per_hour_lowest_advertised_fee_monthly_wins_for_year1":
                     more["partner_terms"]["cutoffs"]["store_category_favorable"]["y1_surplus_cents"]},
        "validation":{"python":sys.version.split()[0],"local_links_checked":local_links,
                      "unique_external_references_in_markdown":len(external),
                      "D1_values_matched":sum(x["numeric_nonkey_values"] for x in first["checks"].values()),
                      "D1_negative_controls":len(first["negative_controls_rejected"]),
                      "D6_values_matched":more["exchange"]["monthly_nonkey_values"]+more["exchange"]["period_values"]},
        "critical_objection":"Payments for uploads or full migrations do not price a separate comparison. Bid counts never estimate entrant conversion.",
        "next_test":"Freeze 30 days of unique public standalone jobs before observation. Fewer than 20 would defeat the modeled monthly supply for these two sources. Never count a posting as cash.",
        "sha256":{p.relative_to(ROOT).as_posix():digest(p.relative_to(ROOT)) for p in sorted(ROOT.rglob("*"))
                  if p.is_file() and p.name!="Summary.json"}
    }
    (ROOT/"Summary.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    checked = data("Summary.json")
    assert checked==report
    print("Validated",report["validation"],"files",len(report["sha256"]))


if __name__ == "__main__":
    main()
