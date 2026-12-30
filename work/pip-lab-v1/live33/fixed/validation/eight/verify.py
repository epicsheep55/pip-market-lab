"""Replay isolated definitions only, with synthetic inputs and no service clients."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
FIX = HERE.parents[1]
TESTS = ("integrated.py", "overlap/verify.py", "overlap/challenge.py",
         "critic/verify.py", "critic/batch.py")
OWN = TESTS + ("guard.py", "issuer.py", "critic/FirstGuard.txt", "critic/SecondGuard.txt",
               "verify.py", "Owners.json")
OTHER = ("operator/study/release.py", "operator/trial02.json", "operator/trial03.json",
         "routing/control/dispatcher.py", "routing/control/prices.py",
         "execution/screen/public_safety.py", "robustness/observations/public_observations.py")
STAGED = ("core/models.py", "core/limits.py", "agents/trade.py", "agents/risk.py",
          "agents/proof.py", "agents/common.py", "agents/strength.py", "live/admission.py",
          "data/entry_quotes.py", "data/route_preview.py", "data/select_preview.py",
          "data/reference_rate.py", "data/recheck.py", "data/reference_deadline.py",
          "data/creator.py", "data/evidence.py", "data/feeds.py", "data/flow_continuity.py",
          "data/launch_origin.py", "data/volume_windows.py")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def hashes():
    pins={p:digest(FIX/p) for p in OTHER}
    sources={}
    for trial in ("trial02", "trial03"):
        manifest=json.loads((FIX/"operator"/(trial+".json")).read_bytes())
        for path in STAGED:
            sha=digest(FIX/"operator"/trial/path)
            assert sha==manifest[path]==sources.setdefault(path,sha), path
    return dict(owned={p:digest(HERE/p) for p in OWN},other=pins,common_staged=sources)


def compute():
    if not __debug__ or sys.version_info[:2]!=(3,12):
        raise ValueError("Python 3.12 with assertions required")
    inputs=hashes()
    results={path:runpy.run_path(str(HERE/path))["verify"]() for path in TESTS}
    orders,history,helper,clock,batch=results.values()
    assert orders["native_order"]["bound_rate"] is None and not history["ordinary_order_rate_bound"]
    assert orders["dispatcher_control"]["current"] and history["study_order_rate_bound"]
    assert history["public_creator_history"] is helper["unknown_history_complete"] is False
    assert history["report_only_adverse_flags_omitted"]==dict(dev_rugs=1,dev_dumps=1)
    assert all(helper["incomplete_prior_flags"].values()) and not helper["helper_io"]
    assert clock["fixed_guard"]["attempts"]==153 and not clock["fixed_guard"]["defects"]
    assert batch["prior_checks_match"] and batch["individual_cases"]==clock["fixed_guard"]["attempts"]
    for step in ("review","publish"):
        assert batch["common"][step]==dict(prior=[True,True],exact=[True,True],delayed=[False,True])
    assert hashes()==inputs
    return json.loads(json.dumps(dict(sha256=inputs,tests=results),allow_nan=False))


def verify():
    prior=json.loads((HERE/"Result.json").read_bytes())
    if hashes()!=prior["sha256"] or compute()!=prior:
        raise ValueError("Evidence, code or outcomes changed")
    owners=json.loads((HERE/"Owners.json").read_bytes())
    assert [r["id"] for r in owners]==["validation","overlap","critic"]
    assert all(r["task"] and (HERE/r["file"]).is_file() for r in owners)
    tests=prior["tests"]
    return dict(offline=True,external_requests=0,issuer_history="unknown",
                adverse_report_and_signer_controls=2,guarded_amount=600000,
                dispatch_challenges=len(tests["integrated.py"]["challenges"]),
                clock_cases=tests["critic/verify.py"]["fixed_guard"]["attempts"],
                common_cases=sum(tests["critic/batch.py"][key] for key in ("shared_cases","other_cases")))


if __name__=="__main__":
    print(verify())
