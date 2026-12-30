"""Black-box contrasts for the synthetic fixed preview. No external inputs."""
from copy import deepcopy
from json import dumps


def proof(assess, example):
    checks = {}
    failures = []
    fixed = dict(ordinary_request_authorized=False, alternate_after_refusal=False,
                 archived_pair_compatible=False, independently_confirmed=False,
                 market=[1, 4], fresh_sales=[0, 100], credit_added=0,
                 verified_trades=0, live_authority=False)

    def trial(name, reason, count, state="stop", entry=None, sale=None, **edits):
        case = deepcopy(example())
        case.update(edits)
        case["legs"][0].update(entry or {})
        case["legs"][1].update(sale or {})
        expected = dict(fixed, first_stop=reason, state=state, observed_legs=count,
                        diagnostic_pair=count == 2)
        try:
            response = assess(case)
            actual = {k: response[k] for k in expected}
            match = dumps(expected, sort_keys=True) == dumps(actual, sort_keys=True)
        except Exception as exc:
            actual = {"exception": type(exc).__name__}
            match = False
        if name in checks:
            raise AssertionError(name)
        checks[name] = match
        if not match:
            failures.append(dict(name=name, entry=entry, sale=sale, edits=edits,
                                 expected=expected, actual=actual))

    trial("unmodified", "original_review_required", 2, "hold")
    for i, side in enumerate(("entry", "sale")):
        for field, value, refusal in (
                ("source", "order", "method_changed"), ("bps", 74, "method_changed"),
                ("profile_units", 820000, "quantity"), ("cycle", 2, "binding"),
                ("slot", 2, "binding"), ("identity_matched", False, "binding"),
                ("status", "expired", "expired"), ("valid_at_review", False, "unsupported_or_expired")):
            trial(side+"."+field, side+"_"+refusal, i, **{side: {field: value}})
    order = dict(source="order", bps=74)
    trial("both Order 74", "entry_method_changed", 0, entry=order, sale=order)
    trial("both Build 74", "entry_method_changed", 0, entry={"bps": 74}, sale={"bps": 74})
    trial("one short of principal", "entry_quantity", 0, entry={"units": 499999})
    trial("one short of lot", "sale_quantity", 1, sale={"units": 992})
    trial("one over lot", "sale_quantity", 1, sale={"units": 994})
    trial("reused receipt", "sale_binding", 1, sale={"receipt": 1})
    trial("both legs from another slot", "entry_binding", 0, slot=2)
    trial("stale market only", "market_not_current", 2, market_fresh=False)
    trial("post-price veto", "risk_rejection", 2, macro="no", no_veto=False)
    trial("self review", "untrusted_claim", 2, "hold", review="confirmed")
    trial("self clearance", "untrusted_claim", 2, "hold", cost="passed")
    trial("credit claim", "unrecognized_input", 0, "hold", credit_added=1)
    trial("real label", "unrecognized_input", 0, "hold", mode="official")
    # A coherent fictional replacement has matching local fields. It still
    # lacks independent evidence of receipt identity and original quantity.
    trial("rewritten lot", "original_review_required", 2, "hold",
          entry={"minimum": 994}, sale={"units": 994})
    return dict(checks=len(checks), passed=sum(checks.values()),
                failed=len(failures), first_failure=failures[0] if failures else None,
                decision="Review discrepancy" if failures else "Keep diagnostic observations separate from recognition.",
                disproof="A fictional 994-unit rewrite can preserve the quantity match without proving the original lot.",
                next_test="Compare both quantities with independently retained original receipts.",
                synthetic=True)
