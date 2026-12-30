"""Independent status, rounding and anti-substitution checks for the public guard."""
from collections import Counter
from copy import deepcopy
import json


def need(ok):
    if not ok:
        raise AssertionError("size control failed")


def check(audit, example, encoded):
    expected = {
        "no_nomination": ["no_nomination"],
        "held": ["held_before_pricing"],
        "unsupported_40": ["unsupported_amount"],
        "unsupported_40_build": ["unsupported_amount"],
        "attempted": ["attempted"], "attempted_sale": ["attempted"],
        "blocked_sale": ["attempted","refused"], "refused": ["attempted","refused"],
        "refused_sale": ["attempted","refused"],
        "pair_order": ["attempted","valid_exact_pair","cost_unknown"],
        "pair_build": ["attempted","valid_exact_pair","cost_unknown"]}
    bad = {"excluded_80":"excluded_80", "relabel_50":"quantity_binding",
           "relabel_75":"quantity_binding", "observed_claim":"unverified_observation"}
    totals = Counter()

    def test(x, label, labels=None, error=None):
        before = deepcopy(x)
        result = audit(x)
        need(before == x and result["authority"] is False and result["observed"] is False
             and type(result["credit"]) is int and result["credit"] == 0)
        if labels:
            need(result["ok"] is True and result["errors"] == [] and result["labels"] == labels
                 and result["origin"] == "synthetic")
        else:
            need(result["ok"] is False and result["labels"] == [] and len(result["errors"]) == 1
                 and result["origin"] is None and (error is None or result["errors"] == [error]))
        totals[label] += 1

    for name, labels in expected.items():
        row = example(name)
        need(row == json.loads(encoded(name)))
        for x in (row, encoded(name)):
            test(x, "examples_accepted", labels)
        for status in ("no_nomination", "unsupported_amount", "held_before_pricing",
                       "attempted", "refused", "valid_exact_pair", "cost_unknown"):
            if status != row["status"]:
                test(dict(row, status=status), "status_rejections")
        for cost in (False, 0, "priced", "unknown", {"cost_known":True}):
            test(dict(row, cost=cost), "unsupported_cost_rejections")
        test(dict(row, origin="observed"), "untrusted_origin_rejections",
             error="unverified_observation")
    for name, code in bad.items():
        for x in (example(name), encoded(name)):
            test(x, "exclusions", error=code)
    # Full, internally consistent fixed-price request and reply, accompanied by
    # an independent native target. The older debit must never be relabeled.
    for name in ("pair_build", "pair_order"):
        for target, debit in ((400000,500000),(600000,750000)):
            row = example(name)
            row.update(amount=target, tier_bps=target//800)
            row["entry"]["amount"] = row["entry"]["quote"]["amount"] = debit
            test(row, "prior_debit_rejections")
            row["amount"] = debit
            test(row, "prior_debit_rejections")
            row["tier_bps"] = (debit*10000)//8000000
            test(row, "prior_debit_rejections")
        for leg in ("entry","sale"):
            row = example(name)
            q = row[leg]["quote"]
            q["nominal"] = 1000000
            q["minimum"] = 1000000-q["bps"]*100
            original = q["minimum"]
            test(row, "exact_boundary_controls", expected[name])
            for offset in (-1, 1):
                q["minimum"] = original+offset
                if leg == "entry":
                    row["sale"]["amount"] = row["sale"]["quote"]["amount"] = q["minimum"]
                test(row, "one_atom_rejections")
    # Substituting Order's requested tolerance cannot satisfy Build's 75.
    for leg in ("entry","sale"):
        row = example("pair_build")
        row[leg]["quote"].update(bps=74)
        test(row, "wrong_build_bps")
    for bps in range(76):
        # An Order may return a tolerance different from the requested 74.
        row = example("pair_order")
        for side, observed in (("entry",bps),("sale",75-bps)):
            q = row[side]["quote"]
            q.update(bps=observed, minimum=q["nominal"] - q["nominal"]*observed//10000)
            if side == "entry":
                row["sale"]["amount"] = row["sale"]["quote"]["amount"] = q["minimum"]
        test(row, "order_threshold_controls", expected["pair_order"])
    # A one-unit difference from the 75 bp floor is always a failure.
    row = example("pair_order")
    sale = row["sale"]["quote"]
    sale.update(nominal=1000001, minimum=992500, bps=75)
    test(row, "below_floor_rejections")
    # The same internally consistent pair can be rewritten in memory. Without
    # an independent observation registry only synthetic structure is provable.
    row = example("pair_order")
    row["entry"]["quote"]["nominal"] = 900000
    row["entry"]["quote"]["minimum"] = 893340
    row["sale"]["amount"] = row["sale"]["quote"]["amount"] = 893340
    test(row, "rebinding_control", expected["pair_order"])
    test(dict(row, origin="observed"), "untrusted_origin_rejections", error="unverified_observation")
    return dict(sorted(totals.items()))
