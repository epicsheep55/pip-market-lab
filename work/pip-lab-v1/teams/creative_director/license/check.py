"""Synthetic editorial reconciliation example. No imports of user strategy code."""
from copy import deepcopy
from pathlib import Path
import json

OUT = Path(__file__).resolve().parent
START_CENTS = 800


def reconcile(expected, rows, claim_cents):
    """One currency, sequential positions, all prices and fees in integer cents."""
    def held(reason, row=None):
        return {"status": "hold", "reason": reason, "row": row, "release_net_cents": None}

    def uint(x):
        return type(x) is int and x >= 0

    if type(claim_cents) is not int or not expected or len(set(expected)) != len(expected):
        return held("invalid_declaration")
    observed = [r.get("id") for r in rows]
    if len(set(observed)) != len(observed):
        return held("duplicate")
    if observed != expected:
        return held("manifest")
    cash = START_CENTS
    last = -1
    for r in rows:
        key = r["id"]
        if r.get("status") != "settled":
            return held("unsettled", key)
        times = [r.get(field) for field in ("known", "decided", "bought", "settled")]
        if not all(map(uint, times)) or not last < times[1] or not times[0] <= times[1] < times[2] < times[3]:
            return held("timing", key)
        last = times[3]
        if not uint(r.get("qty")) or not r["qty"] or not uint(r.get("sold")) or r["sold"] != r["qty"]:
            return held("quantity", key)
        if not uint(r.get("entry_unit")) or r["entry_unit"] == 0 or not uint(r.get("exit_unit")):
            return held("missing_price", key)
        if not all(uint(r.get(field)) for field in ("entry_fee", "exit_fee")):
            return held("missing_fee", key)
        debit = r["qty"] * r["entry_unit"] + r["entry_fee"]
        if debit > cash:
            return held("unfunded", key)
        cash += r["sold"] * r["exit_unit"] - r["exit_fee"] - debit
        if cash < 0:
            return held("unfunded", key)
    if cash - START_CENTS != claim_cents:
        return held("headline")
    return {"status": "arithmetic agrees only", "reason": None, "row": None,
            "release_net_cents": claim_cents}


def demo():
    # Whole-unit synthetic outcomes. A +34 cents, B -15 cents.
    rows = [
        dict(id="A", known=1, decided=2, bought=3, settled=4, status="settled",
             qty=2, sold=2, entry_unit=150, exit_unit=170, entry_fee=3, exit_fee=3),
        dict(id="B", known=5, decided=6, bought=7, settled=8, status="settled",
             qty=1, sold=1, entry_unit=200, exit_unit=190, entry_fee=2, exit_fee=3),
    ]
    ids = ["A", "B"]
    tests = []

    def check(label, expected_reason, sample, claim=19, manifest=ids, group="planted"):
        receipt = reconcile(manifest, sample, claim)
        assert receipt["reason"] == expected_reason, (label, receipt)
        assert receipt["release_net_cents"] == (claim if expected_reason is None else None)
        tests.append(dict(group=group, example=label, expected_reason=expected_reason,
                          manifest=manifest, sample=sample, claim_cents=claim, receipt=receipt))

    def changed(**values):
        result = deepcopy(rows)
        result[1].update(values)
        return result

    check("Correct total", None, rows, group="control")
    check("A loss is legitimate", None, rows[1:], -15, ["B"], "control")
    check("Decision used future information", "timing", changed(known=7))
    check("Sold the wrong quantity", "quantity", changed(sold=2))
    check("Missing resale price", "missing_price", changed(exit_unit=None))
    check("Unknown cost", "missing_fee", changed(exit_fee=None))
    check("Gross mislabeled as net", "headline", rows, 30)
    check("A position counted twice", "duplicate", rows + rows[:1], 53)
    check("Losing row dropped", "manifest", rows[:1], 34)
    check("Open price treated as cash", "unsettled", changed(status="open"))
    check("Purchase beyond balance", "unfunded", changed(entry_unit=834), group="extra")
    check("Unknown price differs from zero", None, changed(exit_unit=0), -171, group="extra")
    check("Loss dropped from both declaration and rows", None, rows[:1], 34, ["A"], "blind spot")
    return tests


if __name__ == "__main__":
    cases = demo()
    (OUT / "Cases.json").write_text(json.dumps(cases, indent=2) + "\n", encoding="utf-8")
    print("Controls 2, planted defects 8, extra checks 2, demonstrated blind spot 1")
