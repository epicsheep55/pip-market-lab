"""Fictional necessary conditions only. Never issue approval or change the score."""


def first_position(rows):
    for pos, (_, finding) in enumerate(rows, 1):
        if finding == "unobservable":
            return "unknown"
        if finding == "qualifies":
            return pos
    return None


def proof():
    # First ABBA block. The sole illustrative Order 74 pair is from A4.
    # Each position is a separate original case, even for the same asset.
    rejected = (50, "rejected")
    valid = (50, "qualifies")
    cases = {
        "B_first": (rejected, rejected, valid, valid),
        "B_rejected": (rejected, rejected, rejected, valid),
        "unknown_first": ((None, "unobservable"), rejected, rejected, valid),
        "earlier_other_size": (rejected, rejected, (82, "qualifies"), valid),
    }
    expected = {
        "B_first": (3, 50, False), "B_rejected": (4, 50, True),
        "unknown_first": ("unknown", None, False),
        "earlier_other_size": (3, 82, False),
    }
    findings = {}
    for label, rows in cases.items():
        first = first_position(rows)
        size = rows[first-1][0] if type(first) is int else None
        same_case = first == 4 and size == 50
        if (first, size, same_case) != expected[label]:
            raise AssertionError(label)
        findings[label] = dict(first_market=first, first_size_cents=size,
                               A4_same_case_and_size_established=same_case)
    return dict(checks=len(findings), cases=findings, synthetic=True,
                decision="An Order 74 pair from A4 cannot complete a first qualifying 50¢ Build case at B3.",
                disproof="A recorded rejection permits the search to continue. A missing earlier position leaves priority unresolved. A Build price failure alone does not reject a qualifying market.",
                next_test="Preserve original market order across all sizes. An earlier qualifying 82¢ case stays first. Use the 50¢ subset only to estimate availability.",
                limit="A position match alone cannot establish independent market review at 2/4 or a reviewed same-case, same-profile Order pair at 3/4.",
                credit_added=0, verified_trades=0, live_authority=False)
