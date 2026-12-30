"""Verify the anonymous closed records without importing the study."""
from hashlib import sha256
from pathlib import Path
import json
import re
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent


def read(path):
    return json.loads((HERE/path).read_bytes())


def verify():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated
            and sys.flags.dont_write_bytecode and sys.flags.no_site):
        raise RuntimeError("Use Python 3.12 -B -I -S")
    baseline=set(sys.modules)
    pins=read("Agreement.json")["files"]
    for k,digest in pins.items():
        assert sha256((HERE/k).read_bytes()).hexdigest()==digest,k
    for page in HERE.rglob("*.md"):
        for ref in re.findall(r"\]\(([^)]+)\)",page.read_text(encoding="utf8")):
            assert (page.parent/ref.split("#")[0]).exists(), (page,ref)
    owners=read("Owners.json")
    assert [r["id"] for r in owners]==["ideas","residual","critic"]
    assert all(r["task"] and r["file"] in pins for r in owners)
    def check(path,receipt=None):
        value=run_path(str(HERE/path))["check"]()
        if receipt:
            assert value==read(receipt),receipt
        return value
    primary=check("lead/measure.py","lead/Result.json")
    selection=check("residual/check.py","residual/Selection.json")
    independent=check("critic/check.py","critic/Receipt.json")
    broken=check("critic/joins.py")
    cuts=primary["observed"]
    for label,other in (("all","total"),("slot_1","rank_1"),("slot_2","rank_2"),("slot_3","rank_3"),
                        ("original_three_all","initial_cohort"),("other_markets","later_cohort")):
        m=cuts[label]
        r=selection["counts"][other]
        assert (m["slots"],m["fresh_selections"],m["repeats"],m["safety_refused"],m["assigned"])==(
                r["selected"],r["first"],r["repeated"],r["safety_refused"],r["entry_requests"])
        assert r["entry_requests"]==r["entry_refused"] and r["sale_requests"]==0
    for label,other in (("all","all"),("first","original"),("repeat","repeat")):
        m=cuts[label]
        r=independent[other]
        assert m["slots"]==r["rows"] and 12*m["slots"]==r["votes"]
        assert m["observed_yes"]==m["possible_given_stage"]==r["yes"]
        assert m["roles"]=={k:v for k,v in r["affirmative"].items() if v}
        assert (m["chart_ready"],m["max_yes"],m["chart_and_assigned"])==(
                r["chart"],r["max_recorded_yes"],r["rug_migration_chart"])
        assert r["both_risk"]==r["three_required_chart"]==0
    assert selection["counts"]["order"]["entry_requests"]==4
    assert selection["counts"]["build"]["entry_requests"]==1
    assert primary["refused_prices"]==independent["entry_refusals"]==selection["refusal_reasons"]
    assert primary["upper_given_existing_refusals"]==independent["all"]["ceiling_if_only_missing_information_added"]==7
    assert primary["upper_richer_reference"]==independent["all_inputs_reference_ceiling"]==9
    assert primary["minimum_votes"]==independent["required"]==10
    assert cuts["slot_1"]["markets"]==1 and cuts["slot_1"]["slots"]==12
    assert cuts["original_three_all"]["slots"]==27 and cuts["original_three_all"]["repeats"]==24
    assert cuts["first"]["chart_ready"]==1 and cuts["repeat"]["chart_ready"]==13
    assert primary["assigned_charts"]==[[7,2]]
    assert primary["repeated_amount_changed"]==15
    assert broken["incorrect_distinct"]==3 and broken["valid_distinct"]==1
    assert broken["invalid_later_links"]==primary["changed_amount_chart_ready"]==6
    assert broken["extra_market_links"]==4 and broken["all_later_off_size"]
    assert not {"live","data","httpx","requests","solders"} & {s.split(".")[0] for s in set(sys.modules)-baseline}
    return "12 screens, 8 first, 28 repeat, 5 refused entry previews, 10 total YES, max 2 per review, 0 pairs"


if __name__=="__main__":
    print("PASS",verify())
