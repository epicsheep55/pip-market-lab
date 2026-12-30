"""Counterexamples for the declared projection vocabulary only. No producer import."""
from copy import deepcopy
from json import dumps


FIELDS = (
    "cycle", "slot", "source", "result", "leg", "reason", "split", "hop", "entry_units",
    "both_clocks_matched", "quantity_matched", "identity_matched", "pair_fresh_at_review",
    "fresh_at_observation",
)


def _visible(events):
    rows = [{key: event[key] for key in FIELDS} for event in events]
    return dumps(rows, sort_keys=True, separators=(",", ":")).encode()


def _invent(slot):
    # Labels are illustrative. They are not assertions about a producer's wire format.
    return dict(cycle=1, slot=slot, source="Build", result="complete", leg="both",
                reason="", split=False, hop=False, entry_units=500000,
                both_clocks_matched=True, quantity_matched=True, identity_matched=True,
                pair_fresh_at_review=True, fresh_at_observation=True,
                original_order_retained=True, independent_identity=True, migration_yes=True,
                rug_yes=True, macro_yes=True, veto=None, source_times_retained=True,
                original_entry_receipt="fictional-entry", original_sale_receipt="fictional-sale",
                pair_custody="independent", independent_cost_record=True)


def proof():
    original = [_invent(1), _invent(2)]
    original[0].update(macro_yes=False, veto="Macro", original_entry_receipt="prior-entry",
                       original_sale_receipt="prior-sale")
    shown = _visible(original)
    checks = 0
    indistinguishable = []
    # The second slot is the putative first qualifying row. Keep *both* visible
    # slots unchanged, so simply preserving their numbers cannot fix the loss.
    examples = (
        ("known_macro_veto", 1, dict(macro_yes=False, veto="Macro")),
        ("earlier_slot_also_qualifies", 0, dict(macro_yes=True, veto=None)),
        ("no_independent_original_order", 1, dict(original_order_retained=False)),
        ("missing_market_and_migration_times", 1, dict(source_times_retained=False)),
        ("self_asserted_identity", 1, dict(independent_identity=False)),
        ("absent_original_entry_receipt", 1, dict(original_entry_receipt=None)),
        ("absent_original_sale_receipt", 1, dict(original_sale_receipt=None)),
        ("reviewer_controls_both_labels", 1, dict(pair_custody="self")),
        ("no_independent_cost_record", 1, dict(independent_cost_record=False)),
    )
    for label, index, change in examples:
        altered = deepcopy(original)
        altered[index].update(change)
        if altered == original or set(change).intersection(FIELDS):
            raise ValueError("not a hidden change " + label)
        checks += 1
        if _visible(altered) != shown:
            raise ValueError("projection distinguished " + label)
        checks += 1
        indistinguishable.append(label)
    return {
        "checks": checks,
        "first_counterexample": "The second row has no veto in one history and a known Macro veto in another. Both complete two-row projections are byte-identical.",
        "hidden_changes": indistinguishable,
        "decision": "Use the projected facts only for diagnostics. Hold credit without independently retained original order, approvals, matched receipts and costs.",
        "disproof": "Even two ordered slot numbers do not establish whether the first slot was rejected. A source label and matching flags cannot authenticate the underlying evidence.",
        "next_test": "Require a separate independent record before relying on an identity flag or an apparent first qualifying slot.",
        "limits": "Synthetic events use the declared field list only. No actual producer, eligibility decision, route parser or current market was tested.",
    }
