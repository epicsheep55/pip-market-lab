"""Frozen fictional USD cents. No market inputs or assumptions about accrual."""

from fractions import Fraction


_SALES = ((100_000, 10_000, 10_000), (300_000, 30_000, 20_000), (400_000, 50_000, 0))


def _oracle(net, payment_order):
    """Use differences of capped cumulative cash. Input order is 1-based."""
    bases = tuple(s - r - x if net else s for s, r, x in _SALES)
    assert all(b % 50 == 0 for b in bases)
    uncapped = tuple(b // 50 for b in bases)
    cumulative = [0]
    for i in range(len(payment_order)):
        total = sum(uncapped[t - 1] for t in payment_order[:i + 1])
        cumulative.append(min(13_000, total))
    gross = tuple(b - a for a, b in zip(cumulative, cumulative[1:]))
    assert all(g % 50 == 0 for g in gross)
    fee = cumulative[-1] // 50
    cash = cumulative[-1] - fee
    return dict(gross=gross, collection=fee, cash=cash, face_gap=max(0, 10_000 - cash),
                outlay_gap=max(0, 10_100 - cash), change=cash - 10_100,
                cap_left=13_000 - cumulative[-1])


def check(scenario) -> int:
    """Assert independent frozen cent outcomes against the caller's USD fractions."""
    count = 0
    for base in ("gross", "net"):
        net = base == "net"
        for state, received, expected_cents in (
            ("paid", (1, 2, 3), (12_740, 12_740)),
            ("scheduled", (1, 2), (7_840, 6_468)),
            ("defaulted", (1, 3), (9_800, 8_428)),
            ("overdue", (1, 3), (9_800, 8_428)),
        ):
            terms = dict(base=base, capital="100", entry_pct="1", pool_pct="10",
                         share_pct="20", cap="130", collection_pct="2", periods=3)
            rows = [
                dict(period=i, gross=str(g // 100), refunds=str(r // 100),
                     exclusions=str(x // 100), due=4 if state == "scheduled" and i == 3 else i,
                     paid_at=i if i in received else None,
                     default_at=2 if state == "defaulted" and i == 2 else None)
                for i, (g, r, x) in enumerate(_SALES, 1)
            ]
            expected = _oracle(net, received)
            cash = expected["cash"]
            assert cash == expected_cents[int(net)]
            modeled = scenario(terms, rows, 3)
            cents = dict(gross_paid=sum(expected["gross"]), cash_received=cash,
                         initial_outlay=10_100, recovered_face=10_000 - expected["face_gap"],
                         face_gap=expected["face_gap"], outlay_gap=expected["outlay_gap"],
                         surplus=max(0, expected["change"]), net_cash=expected["change"],
                         cap_remaining=expected["cap_left"])
            for name, value in cents.items():
                assert type(modeled[name]) is Fraction and modeled[name] == Fraction(value, 100), name
            lines = {item["period"]: item for item in modeled["details"]}
            assert len(modeled["details"]) == 3 and set(lines) == {1, 2, 3}
            for i, item in lines.items():
                if i not in received:
                    assert item["status"] == state
                    continue
                gross = expected["gross"][received.index(i)]
                due = ((1600, 5000, 7000) if net else (2000, 6000, 8000))[i - 1]
                assert item["status"] == "paid" and item["clipped"] is (gross < due)
                assert item["entitlement"] == Fraction(due, 100)
                assert item["gross_paid"] == Fraction(gross, 100)
                assert item["collection_fee"] == Fraction(gross // 50, 100)
                assert item["cash_received"] == Fraction(gross - gross // 50, 100)
            count += 1
    return count
