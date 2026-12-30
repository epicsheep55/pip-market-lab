"""Check only completed reports. No sample, market, execution or ledger input."""
from hashlib import sha256
import json
from pathlib import Path


PINS = {
    "costs/round43/Review.md": "fe7f46255124f338d314e2d29525af5fc13711fe2bd3b559a23fefc628c67483",
    "costs/round43/Results.json": "3a983f3d772c670682fabd8e364807e5363ecd70b63b0a45c1f23006a2765ce5",
    "execution/round43/Review.md": "6b4fd8ffa4719ba89edea4be91e64478b4c730cc11ec5df8ee7b3a69a1b7d7aa",
}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _par(principal, back, buy, sell):
    """Integer millionths, original reference test at parity before deposits."""
    _require(all(type(x) is int and x >= 0 for x in (principal, back, buy, sell))
             and principal > 0, "Invalid reference amounts")
    floor = (95 * principal + 99) // 100
    need = floor + buy + sell
    return dict(buy=buy, sell=sell, need95=need, recover=principal + buy + sell,
                delta95=back - need, net=back - buy - sell,
                cash_delta=back - principal - buy - sell,
                equal_cap=(back - floor) // 2 if back >= floor else None)


def _status(data):
    _require(data["conditional_only"] is True and data["live_authority"] is False
             and all(type(data[k]) is int and data[k] == 0
                     for k in ("orders", "verified_fees", "completed_sales")),
             "Evidence scope changed")
    row = data["preserved"]
    _require(row["macro"] is False and row["veto"] is True and row["reason"] == "cost",
             "Original decision changed")


def check(p: Path) -> dict:
    reports = {}
    for name, expected in PINS.items():
        body = (p / name).read_bytes()
        _require(sha256(body).hexdigest() == expected, "Changed completed report " + name)
        reports[name] = body.decode("utf-8")
    data = json.loads(reports["costs/round43/Results.json"])
    _status(data)
    prior = data["preserved"]
    principal, back, fee = data["principal"], data["back"], prior["fee"]
    _require((prior["i"], principal, back, fee) == (132, 500_000, 482_295, 30_000),
             "Different reference example")
    _require("0.482295 USDC as the immediate return minimum on 0.500000 USDC"
             in reports["costs/round43/Review.md"]
             and "Row 132 retained 50¢ in and 48.2295¢ minimum back."
             in reports["execution/round43/Review.md"], "Conflicting reference evidence")
    controls = {}
    for label, charge in (("recorded", fee), ("zero", 0),
                          ("last_equal", 3_647), ("first_equal_failure", 3_648)):
        expected = _par(principal, back, charge, charge)
        saved = data["reference"][label]
        _require(all(saved[k] == v for k, v in expected.items()), "Mismatch for " + label)
        controls[label] = expected
    recorded, zero = controls["recorded"], controls["zero"]
    return dict(
        source="PIP-376, checked against the PIP-375 review", row=prior["i"],
        quote_currency="USDC", scale=1_000_000, principal=principal, back=back,
        back_kind="Immediate reverse minimum, not realized proceeds",
        fee=fee, fee_kind="Reference estimate per side at parity, not an incurred charge",
        need95=recorded["need95"], shortfall95=-recorded["delta95"],
        recover_before_deposits=recorded["recover"], net_at_minimum=recorded["net"],
        zero_network_fee_need95=zero["need95"],
        zero_network_fee_uncovered_principal=-zero["cash_delta"],
        equal_fee_limit_for_95_only=zero["equal_cap"],
        total_fee_limit_for_95_only=zero["delta95"],
        macro=prior["macro"], veto=prior["veto"], reason=prior["reason"],
        orders=data["orders"], verified_fees=data["verified_fees"],
        completed_sales=data["completed_sales"], live_authority=False,
        instrument_match=None, lot_match=None, historical_exit_match=None,
        transferable=False, comparison="A USDC notional alone cannot identify a historical "
            "USDT instrument, quantity, venue, fee, exit or refund.")


def tests():
    """Invented examples only. Do not read any archived inputs here."""
    cases = (
        # principal, minimum, buy, sell, 95% margin, recovery margin, equal limit
        (100, 95, 0, 0, 0, -5, 0),
        (100, 94, 0, 0, -1, -6, None),
        (100, 100, 2, 3, 0, -5, 2),
        (100, 100, 3, 3, -1, -6, 2),
        (100, 104, 2, 2, 5, 0, 4),
        (101, 95, 0, 0, -1, -6, None),
        (101, 96, 0, 0, 0, -5, 0),
        (1, 1, 0, 0, 0, 0, 0),
    )
    for principal, back, buy, sell, margin, recovery, cap in cases:
        result = _par(principal, back, buy, sell)
        assert (result["delta95"], result["cash_delta"], result["equal_cap"]) == (
            margin, recovery, cap)
        assert result["recover"] == back - recovery and result["need95"] == back - margin
        assert result["net"] == principal + recovery
    original = dict(conditional_only=True, live_authority=False, orders=0, verified_fees=0,
                    completed_sales=0, preserved=dict(macro=False, veto=True, reason="cost"))
    _status(original)
    failures = (
        (_par, (100, None, 0, 0)), (_par, (100, 90, False, 0)), (_par, (100, 90, -1, 0)),
        (_status, (dict(original, verified_fees=1),)),
        (_status, (dict(original, completed_sales=1),)),
        (_status, (dict(original, live_authority=True),)),
        (_status, (dict(original, preserved=dict(original["preserved"], veto=False)),)),
    )
    for fn, args in failures:
        try:
            fn(*args)
        except ValueError:
            continue
        raise AssertionError("Malformed amounts or changed decision accepted")
    return len(cases) + 1 + len(failures)
