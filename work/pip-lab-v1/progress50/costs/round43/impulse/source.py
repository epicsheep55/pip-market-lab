"""PIP-376. Inspect archived Python as static text. Never load any of its code."""
from decimal import Decimal as D, ROUND_CEILING
from hashlib import sha256
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3] / "steps" / "screen" / "strict"
PINS = {
    "core/models.py": "b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a",
    "core/voting_engine.py": "73ef1fc0ed406bc431dd96e211108bf8aa43f1e5782c311b58c007c7897e6470",
    "agents/common.py": "5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1",
    "agents/trade.py": "c15791f391a7998c796821523f381e0201c3b1361f05963ed600a21131c3298e",
    "agents/proof.py": "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
    "core/pipeline.py": "0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687",
}


def _synthetic(btc=0, sol=0, volatility=0, *, reference=True, source="live", mark=None):
    def valid(x, lo, hi):
        return type(x) in (int, float) and lo <= x <= hi

    if source == "live" and not reference and valid(mark, .01, 100_000):
        return (D(str(mark)) * D(".00005")).quantize(D(".0001"), rounding=ROUND_CEILING)
    calm = valid(btc, -2, 100) and valid(sol, -3, 100) and valid(volatility, 0, 12)
    return D(".02") if calm else D(".03")


def tests():
    # One static check per pinned file, including the cited line anchors.
    anchors = {
        "core/models.py": {19: "GAS_USD = 0.02", 156: "gas_usd: float = GAS_USD"},
        "core/voting_engine.py": {76: "plan_and_limits(token, book)", 83: "Plan(0, 100)"},
        "agents/common.py": {35: "type(x) in (int, float) and low <= x <= high"},
        "agents/trade.py": {
            25: "number(c.btc_change_pct, -2, 100) and number(c.sol_change_pct, -3, 100)",
            26: "number(c.volatility_pct, 0, 12)",
            43: "gas = GAS_USD if calm else round(GAS_USD + .01, 2)",
            44: 'c.source == "live" and not book.get("reference_only")',
            45: 'number(book.get("sol_price"), .01, 100000)',
            46: 'Decimal("0.00005")', 47: 'Decimal(".0001"), rounding=ROUND_CEILING',
            48: "return Plan(amount, slip, gas)", 73: "(debit - gas) * factor ** 2 - gas",
            110: "per leg before rent",
        },
        "agents/proof.py": {
            99: "fees = 2 * Decimal(str(p.gas_usd)) * 1_000_000",
            100: "return debit, proceeds - fees, fees", 114: 'net < debit * Decimal(".95")',
        },
        "core/pipeline.py": {837: 'not scan["reference_only"]', 839: "scan.update(cost_preview("},
    }
    for name, pin in PINS.items():
        raw = (ROOT / name).read_bytes()
        assert sha256(raw).hexdigest() == pin, name
        lines = raw.decode("utf-8").splitlines()
        for number, pattern in anchors[name].items():
            assert pattern in lines[number - 1], (name, number)

    cases = (
        (dict(btc=-2, sol=-3, volatility=0), ".02"),
        (dict(btc=100, sol=100, volatility=12), ".02"),
        (dict(btc=-2.01), ".03"),
        (dict(sol=-3.01), ".03"),
        (dict(volatility=12.01), ".03"),
        (dict(volatility=None), ".03"),
        (dict(btc=None, mark=60), ".03"),
        (dict(sol=None), ".03"),
        (dict(btc=True), ".03"),
        (dict(mark=60), ".02"),
        (dict(reference=False, mark=60), ".0030"),
        (dict(reference=False, mark=60.01, volatility=None), ".0031"),
        (dict(reference=False, mark=None, volatility=None), ".03"),
        (dict(reference=False, source="paper", mark=60), ".02"),
    )
    for inputs, expected in cases:
        assert _synthetic(**inputs) == D(expected), inputs
    # Hypothetical 50-cent entry at par, before rent. Isolate the quote gate.
    fees = 2 * _synthetic(btc=None) * 1_000_000
    assert fees == 60_000
    assert 535_000 - fees == 500_000 * D(".95")
    assert 534_999 - fees < 500_000 * D(".95")
    return len(PINS) + len(cases) + 3
