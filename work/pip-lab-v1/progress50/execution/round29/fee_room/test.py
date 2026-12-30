"""Independent synthetic boundary oracle compared with the isolated parser."""
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from runpy import run_path
import json

assert __debug__
source = Path(__file__).resolve().parents[6] / "outputs/crypto_consensus/data"
entry = (source / "entry_quotes.py").read_text(encoding="utf-8")
reader = (source / "market_checks.py").read_text(encoding="utf-8")
assert 'await _request(client, "GET", QUOTE,' in entry and 'impact = _impact(data)' in entry
assert 'parse_float=Decimal if url == QUOTE else float' in reader
assert 'if "priceImpact" not in data:' in entry
assert 'if exact > Decimal(str(MAX_SLIPPAGE_PCT)) and value <= MAX_SLIPPAGE_PCT:' in entry
harness = run_path(str(Path(__file__).resolve().parents[1] / "cash_cap/harness.py"))


def observed(d):
    try:
        return harness["impact"](d) <= 1
    except harness["Unavailable"]:
        return False


def within_cap(d):
    # Independent inequality on the supplied, syntactically valid examples.
    if "priceImpact" in d:
        v = d["priceImpact"]
        return type(v) in (int, float, Decimal) and abs(Fraction(v)) <= 1
    return abs(Fraction(d["priceImpactPct"])) <= Fraction(1, 100)


def cases():
    for sign in ("", "-"):
        for digits, allowed, loses in (
            ("0.99999999999999999", True, False), ("1", True, False),
            ("1.0", True, False), ("1.00000000000000001", False, True),
            ("1.0000000000000001", False, True), ("100000000000000005e-17", False, True),
            ("1.00000000000000011102230246251565404236316680908203125", False, True),
            ("1.00000000000000011102230246251565404236316680908203126", False, False),
            ("1.0000000000000002", False, False)):
            yield '{"priceImpact":' + sign + digits + '}', allowed, loses
        for digits, allowed in (("0.0099999999999999999", True), ("0.01", True),
                                ("0.010000000000000001", False), ("1.0000000000000001e-2", False)):
            yield json.dumps({"priceImpactPct": sign + digits}), allowed, False
    yield '{"priceImpact":null,"priceImpactPct":"0"}', False, False
    yield '{"priceImpact":false,"priceImpactPct":"0"}', False, False
    yield '{"priceImpact":0,"priceImpactPct":"0.03"}', True, False
    yield '{"priceImpact":-2,"priceImpactPct":"0"}', False, False


if __name__ == "__main__":
    count = losses = 0
    for body, allowed, loses in cases():
        precise = json.loads(body, parse_float=Decimal)
        binary = json.loads(body)
        assert within_cap(precise) is allowed
        assert within_cap(binary) is (allowed or loses)
        assert observed(precise) is allowed
        assert observed(binary) is (allowed or loses)
        if loses:
            assert abs(binary["priceImpact"]) == 1 and abs(float(precise["priceImpact"])) == 1
            print(precise["priceImpact"], "would become", binary["priceImpact"])
            losses += 1
        count += 1
    print(count, "cases passed,", losses, "false passes with float-first parsing")
