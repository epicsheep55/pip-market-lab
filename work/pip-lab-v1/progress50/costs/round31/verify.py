"""Verify the new fixed-lot calculation without importing any application module."""
from decimal import Decimal, ROUND_CEILING, localcontext
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
ARCHIVE = LAB / "entry_clock/boundary3/scratch"
CODE = ("agents/trade.py", "agents/proof.py", "live/preflight.py", "live/admission.py",
        "live/exchange.py", "core/limits.py")
EVIDENCE = ("teams/practical_limits/Review.md", "teams/limits_review/Review.md",
            "teams/setup_thresholds/README.md", "teams/setup_thresholds/Plan.md",
            "teams/setup_thresholds/thresholds.py", "teams/tracker_identity/Review.md",
            "teams/tracker_clue/README.md", "teams/tracker_control/Review-v4.md",
            "fee_model/README.md", "teams/fee_message_check/Scope.md", "teams/fee_message_check/Review.md",
            "progress50/costs/round29/Results.json", "progress50/costs/round29/Review.md",
            "progress50/costs/round29/Scope.md")


def exact(x):
    if type(x) is F:
        return x.numerator if x.denominator == 1 else str(x)
    raise TypeError(type(x))


def encode(obj):
    return (json.dumps(obj, sort_keys=True, indent=2, default=exact) + "\n").encode("ascii")


def stamp(path):
    return sha256(path.read_bytes()).hexdigest()


def freeze():
    parts = sorted(HERE.glob("*/*.py"))
    assert len(parts) == 9
    paths = parts + [HERE/n for n in ("Plan.md", "verify.py", "contrast.py")]
    paths += [LAB/n for n in EVIDENCE] + [ARCHIVE/n for n in CODE]
    hashes = {f.relative_to(LAB).as_posix(): stamp(f) for f in paths}
    receipt = HERE / "Frozen.json"
    if sys.argv[1:] == ["freeze"]:
        # Source text hashes only, captured once. Replay uses the archived copies.
        installed = LAB.parents[1] / "outputs/crypto_consensus"
        static = {name: stamp(installed/name) for name in CODE}
        assert static == {name: stamp(ARCHIVE/name) for name in CODE}
        with receipt.open("xb") as stream:
            stream.write(encode(dict(research=hashes, matched_static_sources=static)))
    saved = json.loads(receipt.read_bytes())
    assert saved["research"] == hashes and saved["matched_static_sources"] == {n: stamp(ARCHIVE/n) for n in CODE}
    return stamp(receipt)


def check_limits(api, study):
    evaluate = api["evaluate"]
    step = F(1, 1_000_000)
    comparisons = 0
    for row in study["setups"]:
        entry, rent = row["entry_lamports"], row["rent_lamports"]
        for key, limit, strict in (("cap", row["cap_inclusive"], False),
                                   ("mark", row["mark_exclusive"], True)):
            verdicts = [evaluate(limit+d, 490_993, rent, entry)[key] for d in (-step, F(0), step)]
            assert verdicts == [True, not strict, False], (row, verdicts)
            comparisons += 1
    for row in study["sales"].values():
        sale, top = row["sale"], row["rounded_scanner_max"]
        for p in (top-step, top, top+step, F(45), F(60), F(75)):
            with localcontext() as ctx:
                ctx.prec = 96
                price = Decimal(p.numerator)/Decimal(p.denominator)
                amount = (Decimal("0.00005")*price).quantize(Decimal(".0001"), rounding=ROUND_CEILING)
                actual = Decimal(str(float(amount)))*1_000_000
            observed = evaluate(p, sale, 0, 50_000)
            assert actual == observed["scanner_per_leg"] and observed["scanner"] == (p <= top)
        for item in row["fee_profiles"].values():
            p, entry = item["prepared_max"], item["entry_lamports"]
            assert evaluate(p, sale, 0, entry)["recovery"]
            assert not evaluate(p+step, sale, 0, entry)["recovery"]
            cash_top, exit_fee = item["paid_fee_only_max"], item["exit_lamports"]
            assert sale - (entry+exit_fee)*cash_top/1000 == 475_000
    return comparisons


def challenge(api, study):
    # Same minimum and fee at the same illustrative price, only the setup changes.
    rows = [r for r in study["comparisons"] if r["quote"] == "first"
            and r["sol_scenario"] == 45 and r["entry_lamports"] == 50_000]
    no_rent, = [r for r in rows if r["setup"] == "none"]
    both, = [r for r in rows if r["setup"] == "destination170_bridge"]
    assert not no_rent["checks"]["reference"] and no_rent["arithmetic_only"]
    assert no_rent["net_with_ceiling_sale"] == -13_149
    assert all(both["checks"][key] for key in ("scanner", "cap", "recovery", "initial_floor"))
    assert not both["checks"]["mark"] and not both["arithmetic_only"]
    assert len(study["setups"]) == 36 and len(study["comparisons"]) == 72
    for r in study["comparisons"]:
        assert r["net_with_ceiling_sale"] < 0
        assert r["checks"]["reference"] is False
        if r["checks"]["measurement_needed"]:
            assert F(r["sol_scenario"]) <= min(study["reserve_limits"][key] for key in ("measured165", "measured170"))
    # No lower exit payment can replace the full opening reserve.
    assert api["evaluate"](F(60), 479_260, 0, 21_000)["recovery"]
    assert not api["evaluate"](F(60), 479_260, 0, 50_000)["recovery"]
    # An old refusal need not transfer. The converse is also false for isolated recovery.
    extreme = api["evaluate"](F(400_000_001, 1_000_000), 515_000, 0, 50_000)
    assert extreme["reference"] and not extreme["scanner"] and not extreme["initial_floor"]


def main():
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.no_site
            and sys.flags.dont_write_bytecode and sys.flags.isolated
            and sys.argv[1:] in ([], ["freeze"], ["save"])):
        raise SystemExit("Use Python 3.12 -B -I -S verify.py [freeze or save]")
    pin = freeze()
    print("Frozen", pin)
    if sys.argv[1:] == ["freeze"]:
        return
    api = run_path(str(HERE / "contrast.py"))
    checks = {}
    for specialist, module in api["modules"].items():
        checks[specialist] = module["check"]()
        print(specialist, checks[specialist])
    critic = run_path(str(HERE/"critic/challenge.py"))
    checks["critic"] = critic["challenge"](api["evaluate"])
    print("critic", checks["critic"])
    study = api["study"]()
    study["setup_boundaries_verified"] = check_limits(api, study)
    challenge(api, study)
    study.update(frozen=pin, checks=checks)
    raw = encode(study)
    output = HERE / "Limits.json"
    if sys.argv[1:] == ["save"]:
        with output.open("xb") as stream:
            stream.write(raw)
    assert output.read_bytes() == raw
    print("Verified", stamp(output), study["counts"])


if __name__ == "__main__":
    main()
