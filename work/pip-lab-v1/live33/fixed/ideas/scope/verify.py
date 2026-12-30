"""Read-only check of the study's voter boundary. No study data dependencies."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import sys
import re


HERE=Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE/name).read_bytes())


def verify():
    if sys.version_info[:2]!=(3,12) or not __debug__ or not (
            sys.flags.isolated and sys.flags.dont_write_bytecode and sys.flags.no_site):
        raise RuntimeError("Use Python 3.12 -B -I -S")
    before=set(sys.modules)
    pins=read("Agreement.json")["files"]
    for name,pin in pins.items():
        assert sha256((HERE/name).read_bytes()).hexdigest()==pin, name
    for doc in HERE.rglob("*.md"):
        for link in re.findall(r"\]\(([^)]+)\)",doc.read_text(encoding="utf8")):
            assert (doc.parent/link.split("#")[0]).exists(), (doc,link)
    owners=read("Owners.json")
    assert [r["id"] for r in owners]==["ideas","residual","critic"]
    assert all(r["task"] and r["file"] in pins for r in owners)
    def repeat(check,expected):
        x=run_path(str(HERE/check))["check"]()
        assert x==read(expected),check
        return x
    fields=repeat("residual/check.py","residual/Scope.json")
    witness=repeat("lead/ballots.py","lead/Witness.json")
    critic=repeat("critic/check.py","critic/Votes.json")
    costs=run_path(str(HERE/"critic/estimate.py"))["check"]()
    assert witness["release"]==critic["release_sha256"]
    assert fields["upper_bound"]==critic["release_ceiling"]==4
    assert set(critic["unavailable_inputs"])==set(fields["absent_requirements"])
    assert set(critic["reference_no"])==set(fields["reference_no"])
    views=witness["counts"]
    assert set(views["study"]["yes"])==set(fields["conditional"])
    assert fields["followup"]["repeat_mint_upper_bound"]==views["repeat"]["yes_count"]==0
    assert fields["followup"]["without_verified_quote_upper_bound"]==views["no_quote"]["yes_count"]==2
    assert views["ordinary_reference"]["yes_count"]==critic["unrestricted_reference_ceiling"]==9
    assert len(critic["outside_scope_missing_fields"])==16 and len(critic["voter_input_cases"])==7
    for k,v in [("study","complete_minima"),("repeat","repeat_rising_chart"),
                ("no_quote","screened_no_route"),("first_no_chart","complete_no_chart")]:
        independent=critic["voter_input_cases"][v]
        assert not independent["approved"] and sorted(views[k]["yes"])==independent["yes"]
    for k,v in [("direct_same_fees","fixed"),("direct_synthetic_mark","artificial_mark")]:
        assert views[k]["gas_micro"]==costs[v]["allowance_micro"]
        assert views[k]["planning_estimate_ok"]==costs[v]["estimate_pass"]
    assert not {"live","data","httpx","requests","solders"} & {s.split(".")[0] for s in set(sys.modules)-before}
    return "4/12 ceiling, 2 unquoted, 0 repeat, 9 full reference, 23 independent cases, zero observations"


if __name__=="__main__":
    print("PASS",verify())
