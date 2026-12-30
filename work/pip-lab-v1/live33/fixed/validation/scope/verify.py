"""Recheck the offline evidence against the recorded lab sources."""
from hashlib import sha256
import json
from pathlib import Path
import runpy


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
TRIAL = LAB / "operator/trial02"
CHECKS = ("cases.py", "overlap/verify.py", "critic/verify.py")
INPUTS = ("execution/screen/public_safety.py", "opportunity/discovery/discover.py",
          "robustness/observations/public_observations.py", "routing/control/dispatcher.py")
SOURCE = ("agents/common", "agents/market", "agents/proof", "agents/risk", "agents/strength",
          "agents/trade", "core/limits", "core/models", "core/opportunities", "core/pipeline",
          "core/voting_engine", "data/creator", "data/entry_quotes", "data/feeds",
          "data/issuer_status", "data/market_checks", "data/recheck", "data/reference_deadline",
          "data/reference_rate", "data/review_memory", "data/route_preview",
          "data/rpc", "data/select_preview", "live/watch")


def pins():
    files = ([LAB/name for name in INPUTS] + [TRIAL/(name+".py") for name in SOURCE]
             + [HERE/name for name in CHECKS])
    return {path.relative_to(LAB).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in files}


def compute():
    if not __debug__:
        raise ValueError("Assertions required")
    before = pins()
    results = {name: runpy.run_path(str(HERE/name))["verify"]() for name in CHECKS}
    if before != pins():
        raise ValueError("Source changed during verification")
    return json.loads(json.dumps(dict(sha256=before, results=results), allow_nan=False))


def verify():
    expected = json.loads((HERE/"Result.json").read_bytes())
    if pins() != expected["sha256"]:
        raise ValueError("Source changed since the recorded study")
    actual = compute()
    if actual != expected:
        raise ValueError("Study result drift")
    owners = json.loads((HERE/"Owners.json").read_bytes())
    assert [entry["id"] for entry in owners] == ["validation", "overlap", "critic"]
    assert all((HERE/entry["file"]).is_file() and entry["task"] for entry in owners)
    result = actual["results"]
    return dict(offline=True, rpc_identity=result["cases.py"]["unconfigured_rpc_identity"],
                handoff_refusals=len(result["overlap/verify.py"]["rejected_at_handoff"]),
                stale_gaps=result["overlap/verify.py"]["selector_after_wait"],
                staged_cases=result["critic/verify.py"]["staged_cases"],
                source_files=len(actual["sha256"]))


if __name__ == "__main__":
    print(verify())
