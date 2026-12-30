"""Static checks on the 50-cent reference example. Never load a browser or execute page code."""
from hashlib import sha256
import json
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[6]
_BASE = "work/pip-lab-v1/progress50/"
SOURCES = {
    _BASE + "steps/window/Counts.json": "a833a6975fa16a3b81689a20b6ac76b010692feadf8865e2801ce1fe5a8de2f7",
    _BASE + "steps/window/Agreement.json": "724dbfd07b735e746301c99b56ace4b7a428e9979746a775c3fa114f66b2b5b6",
    _BASE + "evidence/round36/Review.md": "49e6fec6b69417da09f321b2f6a112b465bb649f9c7d2c161c239ad5c87e1eeb",
    _BASE + "costs/round43/Review.md": "fe7f46255124f338d314e2d29525af5fc13711fe2bd3b559a23fefc628c67483",
}


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _reference():
    records = {}
    for name, expected in SOURCES.items():
        path = _ROOT / name
        _require(path.resolve() == path and path.is_relative_to(_ROOT), "Unexpected source")
        data = path.read_bytes()
        _require(sha256(data).hexdigest() == expected, "Changed reference " + name)
        records[name.removeprefix(_BASE)] = data.decode("utf-8")
    agreement = json.loads(records["steps/window/Agreement.json"])
    counts = json.loads(records["steps/window/Counts.json"])
    _require(agreement["counts"] == SOURCES[_BASE + "steps/window/Counts.json"]
             and agreement["review"] == SOURCES[_BASE + "evidence/round36/Review.md"],
             "Independent review does not match the observation")
    _require(counts["public_only"] is counts["disarmed_before"] is counts["disarmed_after"] is True
             and agreement["cost_credit"] is agreement["price_credit"] is agreement["live_authority"] is False
             and agreement["verified_trades"] == 0, "Reference status changed")
    study = counts["study"]
    _require(study["all"]["usable"] == len(study["comparisons"]) == 1
             and study["all"]["approved"] == 0, "Changed reference count")
    row = study["comparisons"][0]
    _require(row["i"] == 132 and row["pass_charged"] is False and row["pass_zero"] is True,
             "Recorded cost decision changed")
    _require("The recorded Macro vote rejected the case for cost." in records["evidence/round36/Review.md"]
             and "0.482295 USDC" in records["costs/round43/Review.md"]
             and "There was no funded quote, fee measurement or sale." in records["costs/round43/Review.md"],
             "Unverified interpretation of the charge")
    return row


def _amounts(principal, back, side):
    # One micro-USDC is a millionth of a dollar only under the explicit par assumption.
    floor95 = (principal * 95 + 99) // 100
    return dict(required_95=floor95 + 2 * side, gap_95=floor95 + 2 * side - back,
                restore=principal + 2 * side, gap_restore=principal + 2 * side - back)


def proof(model, html):
    if isinstance(html, bytes):
        html = html.decode("utf-8")
    row = _reference()
    p, back, side = row["principal"], row["back"], row["fee"]
    default = _amounts(p, back, side)
    zero = _amounts(p, back, 0)
    last_pass = (back - zero["required_95"]) // 2
    _require(row["charged"] == default["required_95"] and row["zero"] == zero["required_95"]
             and side == 20000 + 10000 and default["gap_95"] > 0 and zero["gap_restore"] > 0,
             "Recorded amounts disagree")
    expected = dict(unit="microdollars", principal=p, minimum=back, fee_per_side=side,
                    zero_fee_required=row["zero"], zero_fee_gain=back - p, required=row["charged"])
    actual = model["funnel"]["fee_test"]
    issues = []
    if set(actual) != set(expected) or any(type(actual[k]) is not type(v) or actual[k] != v
                                           for k, v in expected.items()):
        issues.append("Numerical error in the 50-cent example. Restore the original microdollar amounts.")
    if not all(token in html for token in (
        "threshold=test.zero_fee_required+2*a", "back=test.minimum", "diff=back-threshold",
        "full=test.principal+2*a", "amt(full-back)", "(x/1e4).toFixed(4)+'¢'",
        "String(diff>=0)", "amt(Math.abs(diff))", "amt(threshold)", "amt(full)",
        'min="0" max="30000" step="1" value="30000" id="allowance"',
        f'data-fee="{last_pass}"', f'data-fee="{side}"', 'data-fee="0"',
    )):
        issues.append("Numerical check required. Verify the slider, units, boundaries and both per-side allowances.")
    if not all(token in model["steps"][0]["observation"] for token in ("50¢", "48.2295¢", "53.5¢", "Macro Chief said no")):
        issues.append("Reconcile the market observation with the vetoed 50-cent reference.")
    if not all(token in html for token in ("48.2295¢", "2¢ plus a 1¢ buffer each way", "It recorded no actual charge.",
                                            "Before any deposits.", "The recorded veto stands.", "No order went out.")):
        issues.append("Correct the quoted minimum, per-side estimate or missing reference qualifications.")
    if (model["funnel"]["diagnostic_only"] is not True or model["funnel"]["live_authority"] is not False
            or model["funnel"]["approved_markets"] != 0):
        issues.append("Withhold market approval. The example was a vetoed reference check.")
    fixes = []
    if "The quoted minimum back was 48.2295¢." in html:
        fixes.append(dict(original="The quoted minimum back was 48.2295¢.",
                          replacement="At $1 per USDC, the quoted minimum was 48.2295¢ on a 50¢ reference amount. No sale occurred."))
    if "The 50¢ example missed full recovery by 1.7705¢ even with fees set to zero." in model["steps"][2]["observation"]:
        fixes.append(dict(original="The 50¢ example missed full recovery by 1.7705¢ even with fees set to zero.",
                          replacement="At the quoted minimum, the 50¢ example would fall 1.7705¢ short even with zero fees."))
    return dict(result="check required" if issues else "arithmetic verified",
                issues=issues, wording_fixes=fixes, unit="micro-USDC at assumed dollar parity",
                default=default, zero_fee=zero, max_equal_allowance_per_side=last_pass,
                first_failing_equal_allowance=last_pass + 1,
                limit="The minimum falls short of cash recovery even without charges. Passing 95% cannot prove profit. No funded quote, paid fee or sale was observed.")
