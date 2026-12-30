"""Synthetic metamorphic checks for a labels-only batch. No source records."""

from copy import deepcopy
from itertools import product


def _row(p, b, gas, impact, variant):
    plan = dict(amount=p, slippage_pct=0.1, fee_pct=0.3)
    if gas is not None or variant:
        plan["gas_usd"] = gas
    proof = dict(quote_full=True, quote_status="verified", entry_quote_raw={.5: 500000, .82: 820000}[p],
                 tokens_quote_raw=42, return_quote_raw=b, impact_pct=impact, quote_usdc_price=None)
    row = dict(mode="live", source="live", event="skip", entered=False, reference_only=True,
               quote_coverage=True, quote_status="Two-way quote checked", amount=p,
               plan=plan, evidence=proof)
    if variant:
        # Conflicting descriptions and bogus nested economics must not be
        # parsed as evidence or copied to an output field or an output key.
        tag = f"unused-marker-{b}"
        row.update(event="approval", symbol=tag, quote_check="0.82 to 1.000000",
                   notes=[tag], gross_gap="positive", gas_usd=0, realized=b)
        proof.update(notes=[tag], annotations=dict(gas_usd=0, actual_fees=b, spread=0))
        plan.update(label=tag, hints={"rent": 0, "return_quote_raw": 999999})
        return {k: dict(reversed(v.items())) if type(v) is dict else v
                for k, v in reversed(row.items())}
    return row


def _bucket(gap, target, cash, impact):
    return dict(gross_gap=gap, modeled_95=target, modeled_cash=cash, impact_ok=impact,
                actual_fees=None, spread=None, rent=None, realized=None)


def _exact(got, expected):
    if type(got) is not type(expected):
        return False
    if type(expected) is dict:
        return (all(type(k) is str for k in got) and got.keys() == expected.keys()
                and all(_exact(got[k], v) for k, v in expected.items()))
    return got == expected


def tests(aggregate) -> int:
    calls = 0
    for unknown in (False, True):
        label = None if unknown else "mixed"
        expected = dict(status="synthetic", live_authority=False, verified_trades=0, buckets={
            "500000": _bucket("mixed", label, label, False),
            "820000": _bucket("negative", "meets", "negative", True),
        })
        for variant, changed in product((False, True), repeat=2):
            # Both the gross and after-cost signs include negative, zero
            # and positive. Vary individual minima inside the same bands.
            rows = [_row(.5, 489123 if changed else 499842, .02, .25, variant),
                    _row(.5, 500000, .03, .50, variant),
                    _row(.5, 540000, .02, 1.01, variant),
                    _row(.5, 612345 if changed else 540001, .02, .75, variant)]
            if unknown:
                rows.append(_row(.5, 515000, None, .25, variant))
            rows.append(_row(.82, 819999 if changed else 819000, .02, .25, variant))
            for copies in ([1] * len(rows), [13, 2, 1, 1] + [3] * (len(rows) - 4),
                           [1, 1, 2, 17] + [1] * (len(rows) - 4)):
                many = [row for row, count in zip(rows, copies, strict=True)
                        for _ in range(count)]
                for order in (many, many[::-1], many[1::2] + many[::2]):
                    for container in (list, tuple):
                        packet = container(deepcopy(row) for row in order)
                        calls += 1
                        result = aggregate(packet, independently_checked=True)
                        if not _exact(result, expected):
                            raise AssertionError(f"batch {calls} changed labels, types or allowed fields")
    return calls
