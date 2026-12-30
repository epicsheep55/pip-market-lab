"""Minimal fictional contrasts for the PIP-332 fixed preview handoff."""
from copy import deepcopy


def examples():
    # The quoted quantities and self-reported review are deliberately
    # identical. No actual approval, parser, routing proposal or price feed.
    display = dict(scan="example-A", size=500000, minimum=993, reverse_input=993,
                   receipts=["example-buy", "example-sale"], pair_review=True)
    context = dict(reviewer="independent-example", separately_retained=True,
                   entry_size=500000, reverse_for_size=500000,
                   buy_source="Build", return_source="Build", original_sale_input=993,
                   attempt_history=["Build complete"], requested_credit=0)
    edits = {
        "author reviews own evidence": ("reviewer", "author"),
        "review flag without retained review": ("separately_retained", False),
        "reverse borrowed from 82-cent preview": ("reverse_for_size", 820000),
        "Build buy and Order return": ("return_source", "Order"),
        "Order buy and Build return": ("buy_source", "Order"),
        "one unit omitted from reverse receipt": ("original_sale_input", 992),
        "synthetic promotion": ("requested_credit", 1),
    }
    for name, (field, value) in edits.items():
        yield name, deepcopy(display), context.copy(), context | {field:value}
    # Same visible preview, but the second history conceals an earlier
    # refusal and substitutes another endpoint in that same attempt.
    later = context | dict(attempt_history=["Order refused", "Build complete"])
    yield "late substitution", deepcopy(display), context, later


def proof():
    differences = {}
    shared = None
    for name, preview, left, right in examples():
        if shared is None:
            shared = preview
        if (preview != shared or preview["minimum"] != preview["reverse_input"]
                or not preview["pair_review"] or len(set(preview["receipts"])) != 2):
            raise AssertionError("Headline distinction leaked")
        changed = [key for key in left if left[key] != right[key]]
        if name in differences or len(changed) != 1:
            raise AssertionError("Expected one isolated change")
        field = changed[0]
        differences[name] = dict(field=field, before=left[field], after=right[field])
    return dict(checks=len(differences), common_preview=shared, differences=differences,
                decision="Keep all previews hypothetical. No review flag can certify its own source.",
                disproof="Two receipt labels and matching 993-unit quantities survive a change of reviewer, original size, leg source or earlier refusal.",
                next_test="Remove the independent review while preserving both receipt labels and the review flag. The gate must withhold recognition.",
                synthetic=True, verified_trades=0, credit_added=0, live_authority=False)
