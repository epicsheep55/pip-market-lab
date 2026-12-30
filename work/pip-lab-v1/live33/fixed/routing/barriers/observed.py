"""Check one sanitized structural receipt only. Do not infer other requests."""

from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


ROOT = Path(__file__).resolve().parents[3]
PIN = "95e8f27e330e079a45172caeabd476ae0647758dc2d30e065626d71ad18944e3"


def check():
    raw = (ROOT / "operator/split/Observed.json").read_bytes()
    helper = ROOT / "field/routing/split_detail.py"
    if (sha256(raw).hexdigest() != PIN or sha256(helper.read_bytes()).hexdigest() !=
            "d1c380a1ffc7434573cc3232632973e1076b2a9244eeda525badf262757863ca"):
        raise AssertionError("Changed receipt or split diagnostic")
    d = json.loads(raw)
    if (d["cycle"] != 17764 or d["amount_raw"] != 820000 or d["received"] < d["dispatched"]
            or d["status"] != "unsupported route split" or not all(d[k] is True for k in
            ("public", "same_cycle_after", "via_wsol", "watch_only"))):
        raise AssertionError("Unexpected observation")
    bridge, pool = d["steps"]
    if (not bridge["starts_path"] or not bridge["bridge"] or bridge["pool"]
            or bridge["matches_pool"] or pool["starts_path"] or pool["bridge"]
            or not pool["pool"] or not pool["matches_pool"]):
        raise AssertionError("Cannot infer entry from bridge then reviewed pool")
    label = run_path(str(helper))["split_detail"]
    if not all(step["bps_ok"] is True and type(step["alts"]) is int for step in d["steps"]):
        raise AssertionError("Cannot establish basis-point validity or alternative count")
    # The receipt supplies a pass flag, not actual bps. Verify that both valid
    # extremes yield the same predicate for the stated list lengths.
    if [bridge["alts"], pool["alts"]] != [3, 0]:
        raise AssertionError("Unexpected alternative count")
    for bps in (1, 10000):
        reasons = [label(dict(bps=bps, candidateSwaps=[None]*step["alts"])) for step in d["steps"]]
        if reasons != ["candidates_present", "outside_branch"]:
            raise AssertionError("Wrong first failure")
    return dict(cycle=d["cycle"], amount_raw=d["amount_raw"], side="entry", side_inferred=True,
                hop=1, bridge=True, alternatives=3, bps_ok=True, predicate=reasons[0],
                matching_pool_hop=2, earlier_attributed=0)
