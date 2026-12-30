"""Offline adapter for supplied synthetic handoffs. A digest checks consistency, not authorship."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys


LAB = Path(__file__).resolve().parents[3]/"execution"
PINS = {
    "round25/test_integrated.py": "897654c26ef98a6b1302f8c3877da90114df39c91b28bb204bf75adbc95f45ab",
    "round27/test_handoff.py": "82aa2cf76bea7e6c8084cb758aa83cbbe26cd4ae82e1b741efc599b7995991b7",
    "round25/validate.py": "aa970a7fbf0f1ccfe5761412e0cff52a0821caa69dd64490f945263b4f75c918",
    "round25/cash_cap/rule.py": "6f2ee65efc1236b17db35ea0a8ffe27256deea7495bb84d6a9c7ac86d2d609ae",
    "round25/lot_floor/rule.py": "172d58266bfbbf63f12582dd44a7befb19864faf4df12d16aec7613aaedbd98f",
    "round25/stop_gap/rule.py": "a44e63341dee98c9affa0ec7b6298b4b4f306ae67ad9873a1ad4b9ee4cb9eaaf",
    "round25/quote_guard/rule.py": "cc53f79d77886fdb4fe4f0ff35c8921c6213a6ee3cc6b5c4e04e0be1ae9d585b",
    "round25/setup_cost/rule.py": "397bb0b3f1ca6d3f0cd61557cbb85810aae128fcadd6827e6a3b0f5744712f4c",
    "round25/exact_units/rule.py": "81d080356cef8596f107b797f7c7997f786b08fca80d9fae0abccd756bc3ac8d",
    "round25/repeat_asset/rule.py": "0f66a3d9d9162f07a8a7a04281c6c77731076e17e57cbfee78a734a100372f6b",
    "round25/fee_room/rule.py": "f846fe0083993d8a017be8cbad15b509dcbc1108bfc278924ca6c4964744e7b4",
    "round27/handoff.py": "586b7e4a6d32faf816d0707fa60443280883290ce8a246d18feb2557641437f9",
    "round27/cash_cap/rule.py": "432c55a6a3fbcaa20d6f303b68926720802cc5cc03371ee6001e307a2d75b568",
    "round27/lot_floor/rule.py": "735188c27ac4aa006dc55a43071f3dac15f9d7729c50e678d0bf5176b41e8903",
    "round27/stop_gap/rule.py": "de4503d3fff1328a1c2497e80fc9967923f7ab83a4cab5b5a24ee4017f6703d2",
    "round27/quote_guard/rule.py": "098fe4d5c3b2fc38ba699b6cf4aeade4f4ddbc9303333cb20d4108f442a4b644",
    "round27/setup_cost/rule.py": "412de6263cff200bfd03a7ae1ac170ff9945fe40ade3763e283e0bcb4fcea8a4",
    "round27/exact_units/rule.py": "289e4c44aabe6a90a5a7c154c928bc2901032792ac39e9abd652141e302d7ba5",
    "round27/repeat_asset/rule.py": "7edab4973c5c54d22d13847e8f4367439fdc146a03d8774bd3fcb62756375a4f",
    "round27/fee_room/rule.py": "1eb31461b114a442b77ddb55878048df68d796800d9be918d58e0c610f1359be",
}
SOURCES = {"work/pip-lab-v1/progress50/execution/"+name: pin for name, pin in PINS.items()}


def _load():
    if not sys.dont_write_bytecode:
        raise ValueError("read-only import requires Python -B")
    for name, pin in PINS.items():
        path = LAB/name
        if path.resolve() != path or sha256(path.read_bytes()).hexdigest() != pin:
            raise ValueError("changed offline code " + name)
    return run_path(str(LAB/"round27/handoff.py"))["verify"]


_verify = _load()


def example():
    """Return a fresh synthetic control from the prior test generator, with review time in seconds."""
    fixture = run_path(str(LAB/"round27/test_handoff.py"))
    evidence = fixture["evidence"](True)
    return evidence, 1000, json.loads(fixture["seal"](fixture["review"](evidence)))


def _wire(data):
    if type(data) is bytes:
        return data  # Preserve duplicate-key detection and numeric spelling checks.
    if type(data) is not dict:
        raise ValueError("expected JSON object or immutable JSON bytes")
    try:
        return json.dumps(data, ensure_ascii=True, allow_nan=False, sort_keys=True,
                          separators=(",", ":")).encode("ascii")
    except (TypeError, ValueError, ArithmeticError, RecursionError):
        raise ValueError("invalid JSON snapshot") from None


def validate(handoff, review_at, fee_packet):
    """Use the original receipt, exact-lot, time and cost checks. Never issue or reseal a fee review."""
    raw = _wire(handoff)
    fee = None if fee_packet is None else _wire(fee_packet)
    try:
        original = _verify(raw, review_at, fee)
    except (TypeError, AttributeError, ArithmeticError, KeyError, IndexError, RecursionError):
        raise ValueError("malformed synthetic handoff") from None
    if original["approval_granted"] or original["execution_verified"] or original["forward_trades"]:
        raise ValueError("unexpected authority in offline diagnostic")
    comparison = None
    if original["fees_matched"]:
        binding = original["binding"]
        totals = original["totals"]
        principal = binding["principal"]
        required = (19*principal + 19)//20
        after_fees = totals["net_minimum"] - totals["entry_fee"]
        cap_ok = totals["debit"] <= 620_000
        recovery_ok = after_fees >= required
        reasons = original["reasons"]
        if cap_ok != ("cap" not in reasons) or recovery_ok != ("recovery" not in reasons):
            raise ValueError("original cost comparison disagrees")
        comparison = dict(principal=principal, lot=binding["lot"], sale_minimum=binding["sale_minimum"],
                          **totals, after_fees=after_fees, required=required, cap_ok=cap_ok,
                          recovery_ok=recovery_ok, economic_ok=cap_ok and recovery_ok)
    return dict(market_diagnostic=original["diagnostic_eligible"], measured=original["price_measured"],
                consistent=original["fees_matched"], comparison=comparison, target_pair=original["target_pair"],
                reasons=original["reasons"], approval_granted=False, execution_verified=False, forward_trades=0)
