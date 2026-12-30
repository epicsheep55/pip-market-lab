"""PIP-460. A read-only exercise using only artificial aggregates, never a monitoring hook."""
from pathlib import Path
from runpy import run_path
from json import dumps
from hashlib import sha256
import re

D = Path(__file__).resolve().parent
load = lambda file: run_path(str(D/file))
decision = load("decision.py")


def proof():
    pin = decision["freeze_first"]
    summarize = decision["summarize"]
    order = load("controls/sequence.py")["proof"]()
    first = load("controls/freeze.py")["proof"](summarize,pin)
    critic = load("critic/inference.py")["proof"]()
    assert critic["necessary_matches"]["aligned"]==[0]
    assert not critic["necessary_matches"]["veto"] and not critic["necessary_matches"]["different_rows"]
    assert not critic["necessary_matches"]["other_size"]
    checks = 0
    for kind in ("empty","missing","invalid","zero_candidates","observed"):
        slots = [dict(slot=i,kind="observed",batch=dict(critic["same_counts"],
                        now_ms=100000*i,fresh_until_ms=100000*i+1000)) for i in range(1,13)]
        opening = slots[0]
        opening["kind"] = kind
        if kind=="zero_candidates":
            opening["batch"].update(candidates=0,reports=0,requested=0,complete=0,fresh_until_ms=0)
        elif kind!="observed":
            opening["batch"] = None
        out = summarize(slots,pin(opening))
        assert out["first"]==out["slots"][0] and out["slots_2_to_12"]==[11,11]
        assert out["all_12"]==[12 if kind=="observed" else 11,12]
        assert (out["first"]["requested"] is None)==(kind in ("empty","missing","invalid"))
        assert out["prior_market"]==[1,4] and out["prior_sales"]==[0,100]
        assert out["same_row_evidence"]==out["eligibility"]=="unestablished"
        assert not (out["added_sales"] or out["credit_added"] or out["live_authority"])
        checks += 1
    for link in re.findall(r"\]\(([^)]+)\)",(D/"Review.md").read_text(encoding="utf-8")):
        assert (D/link).is_file()
    return dict(synthetic_only=True, order_checks=order["checks"], frozen_checks=first["checks"],
                inference_checks=critic["checks"], integrated_examples=checks,
                review_sha256=sha256((D/"Review.md").read_bytes()).hexdigest(),
                credit_added=0, verified_trades=0, live_authority=False)


if __name__=="__main__":
    print(dumps(proof(),sort_keys=True))
