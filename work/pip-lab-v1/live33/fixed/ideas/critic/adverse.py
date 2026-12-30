"""Synthetic time-order challenge to the mandatory risk votes at a fixed quote."""

from dataclasses import replace
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import runpy


HERE = Path(__file__).resolve().parent


def challenge(evaluate, fixture):
    """Keep the quote and observation unchanged while varying two event clocks."""
    report = []
    for liquidity, entry, returned in ((30000, 500000, 515000), (100000, 1000000, 990000)):
        base = fixture(quoted=True, liquidity=liquidity, whales=3, calm=True,
                       returned=returned, now=1000)
        t = base.token
        if not (base.reference_only is True and base.equity == base.cash == 10
                and base.limits.mode == "fixed" and t.migration_verified is True
                and t.entry_quote_raw == entry and t.return_quote_raw == returned
                and Decimal(str(base.plan.amount)) * 1000000 == entry
                and t.quote_usdc_price == 1 and base.plan.gas_usd == 0.02
                and 20 * (returned - 40000) == 19 * entry
                and t.flow_at == 990 and t.observed_at == 990):
            raise AssertionError(("unexpected synthetic plan or evidence", entry))
        outcomes = {}
        cases = (
            ("control", {}, "YY"),
            ("sale_at_flow", {"sale_at": 990}, "YY"),
            ("sale_after_flow", {"sale_at": 991}, "NY"),
            ("sale_age_120", {"sale_at": 880}, "YY"),
            ("sale_age_121", {"sale_at": 879}, "NY"),
            ("migration_age_90", {"migration_at": 910}, "YY"),
            ("migration_age_91", {"migration_at": 909}, "YN"),
            ("migration_future", {"migration_at": 1001}, "YN"),
            ("both_bad", {"sale_at": 991, "migration_at": 909}, "NN"),
        )
        for case, changes, pair in cases:
            ctx = replace(base, token=replace(t, **changes))
            votes = evaluate(ctx)
            if tuple(v["agent"] for v in votes) != ("RUG_GUARD", "MACRO_CHIEF", "POSITION_SIZER"):
                raise AssertionError(("unexpected ballot order", case))
            expected = tuple("YES" if x == "Y" else "NO" for x in pair + "N")
            if tuple(v["vote"] for v in votes) != expected:
                raise AssertionError((entry, case, expected, votes))
            if pair[0] == "N" and "no recent attributable sale" not in votes[0]["reason"]:
                raise AssertionError(("wrong sale veto", entry, case, votes[0]))
            if pair[1] == "N" and "Migration check expired" not in votes[1]["reason"]:
                raise AssertionError(("wrong migration veto", entry, case, votes[1]))
            outcomes[case] = "".join(v["vote"][0] for v in votes)
        report.append(dict(entry_atoms=entry, returned_atoms=returned, outcomes=outcomes))
    return dict(synthetic=True, now=1000, observed_at=990, flow_at=990,
                order=["RUG_GUARD", "MACRO_CHIEF", "POSITION_SIZER"], tests=report)


def run():
    path = HERE.parent / "lead" / "risk_cases.py"
    digest = sha256(path.read_bytes()).hexdigest()
    if digest != "f8cd1b292c5c6024bf38726c6574ba9fa442cd5640deaf75246e611d620c1933":
        raise AssertionError("Evaluator changed")
    module = runpy.run_path(str(path))
    data = challenge(module["evaluate"], module["fixture"])
    data["evaluator_sha256"] = digest
    data["script_sha256"] = sha256(Path(__file__).read_bytes()).hexdigest()
    return data


def verify():
    actual = run()
    saved = json.loads((HERE / "Adverse.json").read_text(encoding="utf-8"))
    if saved != actual:
        raise AssertionError("Stored timestamp checks differ")
    return actual


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
