"""PIP-341 scope checks on invented profile decisions. No price or fee model."""
from hashlib import sha256
from pathlib import Path


ROOT = Path(__file__).resolve().parents[5]
PROFILE = "progress50/execution/round31/Review.md"
SOURCES = {PROFILE: "ec78471946876d6d975d6bb2ac722b5656f4db2b6b6af0cc2e107ff5fa640849"}
TARGET = {"low": 400000, "middle": 600000, "high": 800000}
UPPER = {"low": 402011, "middle": 603015, "high": 799999}


def _case(tier, *, eligible=True, prescribed=None, quoted=None, reviewed=False,
          debit=None, purchased=False, exit_reviewed=False):
    """Fictional prerequisites, with policy input and total outlay supplied separately."""
    target = TARGET[tier]
    if eligible is not True:
        state = "pre_cost_stop" if eligible is False else "eligibility_unknown"
    elif prescribed is None:
        state = "policy_input_missing"
    elif type(prescribed) is not int or not 0 < prescribed <= UPPER[tier]:
        state = "outside_profile_bound"
    elif quoted is None:
        state = "fresh_pair_missing"
    elif type(quoted) is not int or quoted != prescribed:
        state = "wrong_input"
    elif reviewed is not True or type(debit) is not int or debit <= 0:
        state = "costs_unresolved"
    else:
        state = "illustrative_only"
    # A separate stress label never edits the original disposition or frees cash.
    stress = "unknown"
    if state == "illustrative_only":
        stress = "over" if debit > 620000 else "within"
    if purchased is not True:
        exposure = "not_purchased"
    elif state != "illustrative_only" or exit_reviewed is not True:
        exposure = "outstanding"
    else:
        exposure = "reviewed_exit"
    return dict(tier=tier, target=target, policy_input=prescribed,
                disposition=state, stress_62=stress, exposure=exposure)


def proof():
    checks = 0

    def require(ok, label):
        nonlocal checks
        if not ok:
            raise ValueError(label)
        checks += 1

    raw = (ROOT / PROFILE).read_bytes()
    require(sha256(raw).hexdigest() == SOURCES[PROFILE], "profile note changed")
    note = raw.decode("utf-8")
    for text in ("## Preliminary amounts in cents",
                 "| Balance, $8 initial | $8 | 40 | 60 | 80 | 40 | 80 |",
                 "| $8 | 402,011 | 603,015 | 799,999 |",
                 "Resizing or a changed bound conversion invalidates both legs.",
                 "The 62¢ study ceiling is separate."):
        require(text in note, "missing profile distinction")

    literal = _case("high", prescribed=800000, quoted=800000)
    require(literal["disposition"] == "outside_profile_bound", "nominal principal treated as debit")
    require(literal["stress_62"] == "unknown", "no reviewed total was supplied")
    # The bound itself is not a prescribed amount or a quote.
    require(_case("high")["disposition"] == "policy_input_missing", "inferred policy input")
    adjusted = _case("high", prescribed=790000)
    require(adjusted["target"] == 800000 and adjusted["policy_input"] == 790000
            and adjusted["disposition"] == "fresh_pair_missing", "policy adjustment lost its tier")
    for tier, prescribed, wrong in (("low", 400000, 500000), ("middle", 600000, 750000),
                                     ("high", 790000, 800000), ("high", 790000, 620000)):
        result = _case(tier, prescribed=prescribed, quoted=wrong)
        require(result["disposition"] == "wrong_input" and result["target"] == TARGET[tier],
                "reference substitution or discretionary resizing")
    stopped = _case("low", eligible=False, prescribed=400000, quoted=400000)
    require(stopped["disposition"] == "pre_cost_stop" and stopped["exposure"] == "not_purchased"
            and stopped["stress_62"] == "unknown", "early stop misreported as a cost failure")
    require(_case("middle", eligible=None)["disposition"] == "eligibility_unknown", "missing preflight")
    # Supplied fictional totals only. No charges or affordable size are calculated.
    sample = dict(prescribed=600000, quoted=600000, reviewed=True, purchased=True)
    inside = _case("middle", **sample, debit=620000)
    outside = _case("middle", **sample, debit=620001)
    require(inside["stress_62"] == "within" and outside["stress_62"] == "over",
            "original input confused with total outlay")
    require(inside["disposition"] == outside["disposition"] == "illustrative_only"
            and inside["exposure"] == outside["exposure"] == "outstanding", "stress rewrote original")
    missing = _case("middle", **sample, debit=None)
    require(missing["stress_62"] == "unknown" and missing["exposure"] == "outstanding",
            "missing cost or exit erased a known purchase")
    require(_case("middle", **sample, debit=620000, exit_reviewed=True)["exposure"] == "reviewed_exit",
            "separate exit evidence ignored")
    require(len({stopped["target"], inside["target"], adjusted["target"]}) == 3,
            "collapsed target groups")
    return {
        "checks": checks,
        "targets_micro": dict(TARGET),
        "decision": "Keep the original full-cash $8 balance-mode tier, its independently prescribed input and the reviewed total outlay separate. Compare each tier and exact input separately.",
        "disproof": "The preliminary 80¢ target exceeds the archived 799,999 micro-USDC input bound by one unit. Even the bound cannot establish a price or a permitted size.",
        "stress": "Report the separate 62¢ total-outlay test without replacing the original outcome, resizing the order or releasing an outstanding debit.",
        "limits": "Invented dispositions only. No eligibility, calculation of reserves, order, quote, sale or market credit is established.",
    }
