"""PIP-461 follow-up. Ordinary Python 3.12 only, no app or transport callbacks."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE=Path(__file__).resolve().parent


def build():
    if not __debug__ or sys.version_info[:2]!=(3,12) or not sys.dont_write_bytecode:
        raise RuntimeError("Use Python 3.12 -B -I -S")
    owners=json.loads((HERE/"Owners.json").read_bytes())
    assert len(owners)==len({r["file"] for r in owners})==3
    assert {r["id"] for r in owners}=={"execution","stop_gap","critic"}
    assert all((HERE/r["file"]).is_file() and r["task"] for r in owners)
    paths=sorted(HERE.rglob("*.py"))+[HERE/"Owners.json",HERE/"stop_gap/Extract.json"]
    pins={f.relative_to(HERE).as_posix():sha256(f.read_bytes()).hexdigest() for f in paths}
    def check(name):
        return runpy.run_path(str(HERE/(name+".py")))["check"]()
    chain=check("chain")
    clock=check("adverse")
    main=check("stop_gap/audit")
    display=check("stop_gap/display")
    audit=check("critic/audit")
    adverse=check("critic/clock")
    assert audit["grid"]==sum(audit["counts"].values())==5760
    assert main["proof_limit_s"]==60 and main["pair_limit_s"]==12
    assert max(e["estimated_gap"] for e in chain["cases"])==audit["upper_bound_seconds"]==8
    assert main["message_age_at_deadline_s"]==chain["cases"][1]["age_at_deadline"]
    assert not display["retained_rows_determine_exact_http_deadline"]
    assert display["possible_early_expiry_s"]==8
    assert clock["true_elapsed"]*1000==adverse["review_elapsed_ms"]
    assert clock["recorded_wall_age"]*1000==adverse["review_wall_age_ms"]
    return dict(task="PIP-461",scope="HTTP versus dispatch age",baseline="EOF public reader",
                chain=chain,clock_example=clock,monitor=main,advisory=display,
                independent_grid=audit,independent_clock=adverse,synthetic=True,
                verified_trades=0,external_requests=0,app_changes=0,approval_granted=False,pins=pins)


if __name__=="__main__":
    actual=build()
    receipt=json.loads((HERE/"Result.json").read_bytes())
    assert json.dumps(actual,sort_keys=True)==json.dumps(receipt,sort_keys=True)
    print(json.dumps({"task":actual["task"], "stable_clock_gap_s":8,
                      "elapsed_example":actual["clock_example"],"app_changes":0}))
