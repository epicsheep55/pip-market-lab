"""PIP-94. Negative-only review of two symbolic projections, no executable instructions."""
import hashlib
import json
from pathlib import Path
import runpy
import sys


HERE = Path(__file__).resolve().parent
SOURCES = {"Original": "8e57d8886c32197a81cbf79c7e3cfab22d52f9ae25449ffbb087356feee9a38d"}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def exercise(name):
    path = HERE / (name + ".py")
    assert sha(path) == SOURCES[name]
    model = runpy.run_path(str(path))
    labels = model["STATIC"] + model["WRITABLE"] + model["READONLY"]
    ix = labels.index
    purchase = dict(role="exact quote v2 buy", stackHeight=2, program_role=ix("venue"),
                    payer_role=ix("payer"), pool_role=ix("pool"), tracker_role=ix("tracker"))
    creation = dict(role="ordinary creation", stackHeight=3, program_role=ix("system"),
                    funding_role=ix("payer"), recipient_role=ix("tracker"), new_owner="venue",
                    account_count=2, declared_amount=1, space_consistent=True)
    helper = dict(role="unrelated", stackHeight=2, program_role=ix("helper"), cleared=True)
    controls = model["IndependentChecks"]
    names = tuple(controls.__annotations__)
    assert all(k in names for k in ("evidence_source_trusted", "result_complete",
                                    "no_inconsistent_evidence", "prior_decision_is_refusal"))
    outcomes = {}

    def full():
        return controls(**dict.fromkeys(names, True))

    def trial(case, check, *calls):
        assert case not in outcomes
        facts = dict(version=0, result_error=None, encoding="compiled", writable=model["WRITABLE"],
                     readonly=model["READONLY"], trace=({"outer_position": 1, "calls": calls},))
        result = model["describe"](facts, check)
        assert result.decision == "refused"
        assert result.detail in {model["INCONCLUSIVE"], model["OBSERVED"]}
        outcomes[case] = result.detail == model["OBSERVED"]

    for key in names:
        # Simulate structurally incomplete or overfull records. These do not arise
        # from ordinary dataclass construction. No model class or code is modified.
        incomplete = full()
        del vars(incomplete)[key]
        trial("absent_" + key, incomplete, purchase, creation)
        for label, value in (("false", False), ("null", None), ("numeric", 1)):
            checks = dict.fromkeys(names, True)
            checks[key] = value
            trial(label + "_" + key, controls(**checks), purchase, creation)
    extra = full()
    vars(extra)["unknown_verification"] = True
    trial("extra_field", extra, purchase, creation)
    trial("closed_parent", full(), purchase, helper, creation)
    trial("grandchild", full(), purchase, dict(helper, stackHeight=3), dict(creation, stackHeight=4))
    trial("height_gap", full(), purchase, dict(creation, stackHeight=4))
    trial("null_height", full(), purchase, dict(creation, stackHeight=None))
    trial("wrong_native_program", full(), dict(purchase, program_role=ix("helper")), creation)
    trial("reversed_source", full(), purchase, dict(creation, funding_role=ix("tracker"),
                                                    recipient_role=ix("payer")))
    trial("hidden_extra_account", full(), purchase, dict(creation, account_count=3))
    trial("alternate_create", full(), purchase, dict(creation, role="allow prefund"))
    trial("duplicate_create", full(), purchase, creation, creation)
    trial("unverified_sibling", full(), purchase, creation, dict(helper, cleared=False))
    return {"scope": "Synthetic adverse cases only. No transaction or payment.",
            "source_sha256": SOURCES[name], "negative_cases": len(outcomes),
            "refused": len(outcomes), "inconclusive": len(outcomes) - sum(outcomes.values()),
            "unexpected_specific_detail": sorted(k for k, v in outcomes.items() if v)}


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise RuntimeError("Python 3.12 with assertions required")
    if sys.argv[2:] not in ([], ["--record"]):
        raise RuntimeError("Use source name, and optionally --record once")
    key = sys.argv[1]
    data = exercise(key)
    report = HERE / (key + ".json")
    encoded = (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("ascii")
    if sys.argv[2:] == ["--record"]:
        with report.open("xb") as out:
            out.write(encoded)
    assert report.read_bytes() == encoded
    print(key, data["negative_cases"], "negative cases,", data["inconclusive"], "inconclusive,",
          len(data["unexpected_specific_detail"]), "unexpected details,", data["refused"], "refused")
    print("Receipt", sha(report))
