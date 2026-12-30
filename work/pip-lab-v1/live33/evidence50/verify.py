"""PIP-460. Reconcile fixed receipts and synthetic cases, without writing any files."""
from hashlib import sha256
from json import dumps, loads
from pathlib import Path
from runpy import run_path
import re
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
PINS = {
    "live33/Brief.md":"3b13294e6caf8670224277f33aa85b14756652d77076abaaff09ca7f71ed2acb",
    "relay128/evidence50/Result.json":"a62f2e192387419d3d08316502c3e0a7124d441d54c1fba8ebf489be712e25cd",
    "relay33/evidence50/Result.json":"02b5077aaaf425bd27e70826a91016a8bcfde0127dd0bcd4c8d089c24ae87480",
    "progress50/evidence/round56/Verification.json":"438d8f869f29b79c0ba33277efa9ad884e79e4de262cfc0ea4dfc3db575f1fb4",
    "live33/validation/After.json":"faaa123ab1354b68569a7e80e37f7e072a4a3982da893ba1bc38b5af84f755ae",
}
SUITES = ["witness","next/closed","next/market","next/status"]
SUITES += ["controls/"+n for n in "dependencies close opening retention coverage boundary ballots witness_check status links prospective staged".split()]
SUITES += ["critic/"+n for n in "traps attack oversized projection recheck demand aggregate retraction labels omission reference".split()]


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def encode(value):
    return (dumps(value,sort_keys=True,indent=2,ensure_ascii=False,allow_nan=False)+"\n").encode()


def checked():
    if not __debug__ or sys.version_info[:2] != (3,12):
        raise RuntimeError("Run under Python 3.12 with assertions enabled")
    for rel,pin in PINS.items():
        if sha(LAB/rel) != pin:
            raise ValueError("retained study changed "+rel)
    brief,old,prior,latest,after = PINS
    roadmap = loads((LAB/old).read_bytes())
    previous = loads((LAB/prior).read_bytes())
    observed = loads((LAB/latest).read_bytes())
    assert previous["existing_score"] == roadmap["score"] == [[1,4],[0,1],[0,1],[0,100],[0,4],None]
    assert previous["next_action"] == roadmap["next_action"]
    assert observed["agreed"] and observed["all_rows_vetoed"] and not observed["live_authority"]
    assert (observed["all"]["rows"],observed["all"]["approved"],observed["all"]["usable"]) == (151,0,1)
    assert (observed["exact50"]["rows"],observed["exact50"]["usable"]) == (88,0)
    assert observed["descriptive_only"]["non_target"]["size"] == 820000
    assert previous["fresh_sales"] == observed["verified_trades"] == 0

    owners = loads((HERE/"Owners.json").read_bytes())
    assert [r["id"] for r in owners] == ["evidence50","controls","critic"]
    assert len({r["file"] for r in owners}) == len({r["task"] for r in owners}) == 3
    assert all((HERE/r["file"]).is_file() for r in owners)
    jobs = {n:run_path(str(HERE/(n+".py"))) for n in SUITES}
    reports = {n:job["proof"]() for n,job in jobs.items()}
    first = reports["critic/oversized"]
    fixed = jobs["critic/oversized"]["proof"](run_path(str(HERE/"acceptance.py"))["assess"])
    assert (first["failures"],fixed["failures"]) == (2,0)
    exposed = reports["controls/witness_check"]
    defended = jobs["controls/witness_check"]["proof"](jobs["next/closed"]["check"])
    assert len(exposed["protection_gaps"]) == 7 and not defended["protection_gaps"]
    assert defended["checks"] == 50 and defended["closing_usdc"] == "7.984174"
    assert reports["critic/recheck"]["failures"] == 0
    assert reports["critic/labels"]["cases"] == reports["next/market"]["checks"] == 18
    assert reports["critic/labels"]["rejected"] == 22
    assert reports["controls/links"]["teams"] == len(reports["next/status"]["rows"]) == 11
    assert reports["controls/links"]["links_resolved"] == 24
    assert reports["controls/prospective"]["funding_resolved"]
    assert reports["critic/reference"]["rejected"] == 10
    assert not reports["critic/demand"]["authenticated_pair"]
    for row in reports.values():
        assert int(row["checks"]) > 0 and not row.get("live_authority") and not row.get("verified_trades")
    result = dict(task="PIP-460",score=roadmap["score"],next_action=previous["next_action"],
            reason="The required market is known. No independent original qualified in the archived 151 reviews.",
            checks=roadmap["boundaries"]["step_one"],
            ordering=roadmap["boundaries"]["credit_edges"],
            coverage="A candidate reaches the reader before dispatch is known. Reconcile both still-current receipts for that candidate. Preserve any veto, refusal or missing report.",
            scope="Archived and invented cases only. No new source, order, scheduled work or eligibility.",
            fresh_sales=0,verified_trades=0,credit_added=0,live_authority=False)
    outputs = {"Result.json":encode(result),"Market.json":encode(reports["next/market"]),
               "Status.json":encode(reports["next/status"])}
    docs = ["Review.md","Handoffs.md","critic/Overlap.md","next/Handoff.md"]
    for name in docs:
        path = HERE/name
        for link in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
            target = (path.parent/link.split("#")[0]).resolve()
            if not target.is_relative_to(LAB) or (not target.is_file() and
                    target not in [HERE/item for item in [*outputs,"Tests.json"]]):
                raise ValueError("broken or unapproved link "+link)
    files = [x+".py" for x in SUITES]+["verify.py","acceptance.py","matrix.py","fiction.py","Owners.json"]+docs
    tests = dict(scope="Read-only. These suite checks overlap. The two first-pass failures are required reproductions.",
        inputs=PINS,files={n:sha(HERE/n) for n in files},
        checks={n:r["checks"] for n,r in reports.items()},
        overdraw_failures_before=first["failures"],overdraw_failures_after=fixed["failures"],
        initial_debit_gaps=exposed["protection_gaps"],revised_debit_gaps=defended["protection_gaps"],
        revised_witness_checks=defended["checks"],links=reports["controls/links"]["links_resolved"],
        candidate_label_mutations_rejected=reports["critic/labels"]["rejected"],
        demand_counts=reports["critic/demand"]["funnel_scenarios"],
        staged=reports["controls/staged"]["decision"],aggregate=reports["critic/aggregate"]["disproof"],
        prospective=reports["controls/prospective"]["disproof"],
        attribution=reports["critic/omission"]["disproof"],
        proofs={name:sha256(data).hexdigest() for name,data in outputs.items()})
    outputs["Tests.json"] = encode(tests)
    return outputs


if __name__ == "__main__":
    results = checked()
    for name,data in results.items():
        if (HERE/name).read_bytes() != data:
            raise ValueError("Receipt mismatch "+name)
    print("PIP-460 verified. 11 teams, 18 candidate cases, 22 false labels rejected. Market 1/4, new sales 0/100.")
