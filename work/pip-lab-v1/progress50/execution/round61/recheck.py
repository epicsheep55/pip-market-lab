"""Read only. Python 3.12 -B -I -S. No inputs other than pinned synthetic definitions."""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import runpy
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
A = runpy.run_path(str(HERE / "linked.py"))
C = runpy.run_path(str(HERE / "critic/audit.py"))
S = runpy.run_path(str(HERE / "exact_units/audit.py"))
vote = A["VOTER"]["vote"]


def individual(t):
    first, sh = t["candidates"][0], A["SH"]
    target = SimpleNamespace(mint=first["mint"], pair=first["pool"], dex_id="pumpswap", quote_mint=sh["SOL"])
    labels = {}
    out = []
    for e in t["events"][:2]:
        try:
            out.append(sh["STRICT"](target, e, labels))
        except sh["Hold"]:
            out.append(None)
    return out


def verify():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    A["pinned"](HERE / "Contract.md", "c9aa13ed391c6fd26bf73e72e35fc1fa53530fdf4ca6e7483b9e511d3afb8fd4")
    source = S["check"]()
    assert source["line_checks"] == 46
    fixture, seal, examine, project = (A[k] for k in ("fixture", "seal", "examine", "project"))
    clean = fixture()
    assert seal(clean) == A["BASE"]
    echo = A["rewritten"](deepcopy(clean))
    trial = deepcopy(echo)
    original, edited = clean["events"][1]["body"], trial["events"][1]["body"]
    assert sum(a != b for a,b in zip(original, edited, strict=True)) == 1
    assert json.loads(edited) == json.loads(original) | {"inAmount":"992601"}
    trial["events"][1]["body"] = original
    assert trial == clean
    coherent = C["changed_reverse"](clean, -1)
    assert individual(clean) == [992600, 486374]
    assert individual(echo) == [992600, None]
    assert individual(coherent) == [992600, 486374]
    baseline = project(clean)
    assert baseline.plan.gas_usd == .001 and baseline.token.quote_full is True
    assert baseline.token.entry_quote_raw == 500000 and baseline.token.tokens_quote_raw == 992600
    assert baseline.token.return_quote_raw == 486374 and baseline.token.impact_pct == .25
    facts = {}
    for label, t in (("unchanged",clean), ("sale_echo_plus_one",echo), ("sale_request_and_echo_minus_one",coherent)):
        original_case = t is clean
        held = deepcopy(t)
        # Each mutant gets its own synthetic seal, purely to isolate field validation.
        # The independent summary guard always uses the historical clean pin.
        result = examine(t,seal(t))
        assert t == held and result["body_bound"] is result["kept"] is result["emitted"] is original_case
        assert result["emitted_vote"] == ("YES" if original_case else "NO")
        assert result["copied_vote"] == "YES" and not result["admissible"]
        native = project(t)
        fake = A["overlay"](native, baseline)
        assert A["summary"](fake) == A["summary"](baseline)
        assert native.token.quote_status == ("verified" if original_case else "exit wrong asset or amount")
        if not original_case:
            assert not A["bound"](t, fake) and not A["bound"](clean,native)
            assert not examine(t,A["BASE"])["body_bound"]
            assert native.token.quote_full is False and native.token.quote_pool == native.token.quote_mint_in_scope == ""
            assert all(getattr(native.token,k) is None for k in A["FACTS"][:6]+("quote_usdc_price",))
        ref = project(t,reference=True)
        assert ref.plan.gas_usd == .02 and vote(ref)["vote"] == "NO"
        assert vote(A["overlay"](ref, baseline))["vote"] == "NO"
        facts[label] = dict(sale_echo_raw=json.loads(t["events"][1]["body"])["inAmount"],
            sale_request_raw=str(t["events"][1]["raw"]), leg_checks_alone=all(individual(t)),
            strict_pair=result["kept"], builder_status=native.token.quote_status,
            native_macro=result["emitted_vote"], copied_summary_macro=result["copied_vote"],
            clean_binding=result["body_bound"], reference_macro="NO")
    assert A["bound"](clean, baseline)
    # A genuine original trace cannot justify an altered summary either.
    for field in A["FACTS"]:
        edited = deepcopy(baseline)
        current = getattr(edited.token,field)
        replacement = 1 if type(current) is bool else (1 if current is None else None)
        edited.token = replace(edited.token,**{field:replacement})
        assert not A["bound"](clean,edited)
    for field in ("mint","pair","amount"):
        other = deepcopy(baseline)
        if field == "amount":
            other.plan.amount += .000001
        else:
            other.token = replace(other.token, **{field:"different"})
        assert not A["bound"](clean,other)
    independent = C["check"](fixture,seal,examine)
    assert independent["cases"] == 10
    digest = sha256()
    for f in sorted([HERE/"Contract.md", HERE/"linked.py", HERE/"recheck.py", *HERE.glob("*/audit.py")]):
        digest.update(f.relative_to(HERE).as_posix().encode()+b"\0"+sha256(f.read_bytes()).digest())
    return dict(task="PIP-429", code_sha256=digest.hexdigest(), synthetic_only=True,
                compared=facts, changed_bytes_primary=1, summary_attributes=len(A["FACTS"]),
                changed_summary_holds=11, candidate_context_holds=3,
                buy_minimum_units="992600", return_minimum_micro_usdc="486374",
                exact_units_source_checks=source["line_checks"], critic_cases=independent["cases"],
                high_fee_micro_usdc_per_leg=20000, low_fee_micro_usdc_per_leg=1000,
                new_price_observations=0, live_authority=False, official_credit=0, verified_trades=0)


def render():
    return (json.dumps(verify(),sort_keys=True,indent=2,allow_nan=False)+"\n").encode("ascii")


if __name__ == "__main__":
    if render() != (HERE/"Results.json").read_bytes():
        raise SystemExit("Report mismatch")
    print("PIP-429 verified. Both one-unit discrepancies were withheld. No observations or trades.")
