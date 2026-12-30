"""Construct two successive, invented eligibility windows and quantify turnover."""
from decimal import Decimal
import json
import math
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check import ROOT, digest, load

assert __debug__ and sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode
pins = {
    "Agreement.json": "7f64debbc7db86b578d71d24cf755e468671140e3d125f6197489fb8baa86e18",
    "../Method.json": "75845214b81284304e967bfa0ad3f8254c2b7d12860e6d067c328844abd48f84",
}
for path, expected in pins.items():
    assert digest(ROOT / path) == expected
for path, expected in json.loads((ROOT.parent / "Method.json").read_bytes())["inputs"].items():
    assert digest(ROOT.parent / path) == expected
for path, expected in json.loads((ROOT / "Agreement.json").read_bytes())["rules"].items():
    assert digest(ROOT.parent / path) == expected
rules = [load(ROOT / "rule.py"), load(ROOT.parent / "rule.py")]
illustrations = []
for names in ((), ("SPY",), ("SPY", "EFA")):
    histories = {
        symbol: (1.0,) * 12 + (2.0, math.nextafter(2.0, math.inf) if symbol in names else 2.0)
        for symbol in ("EEM", "EFA", "GLD", "IEF", "IWM", "SPY")
    }
    # Both previously unheld candidates rise by one binary64 step if named.
    # Existing holdings do not move, so the starting weights at month two equal month one.
    before = [f({k: v[:-1] for k, v in histories.items()}) for f in rules]
    after = [f({k: v[1:] for k, v in histories.items()}) for f in rules]
    assert before[0] == before[1] == {"EEM": 4000, "GLD": 1000, "IEF": 1000, "IWM": 4000}
    assert after[0] == after[1] and set(before[0]).isdisjoint(names)
    changes = {k: after[0].get(k, 0) - before[0].get(k, 0) for k in histories}
    assert sum(changes.values()) == 0
    gross_bps = sum(abs(weight) for weight in changes.values())
    assert gross_bps == len(names) * 8000
    usd = Decimal(40000) * gross_bps / 10000
    orders = sum(x != 0 for x in changes.values())
    expense = Decimal(orders) + usd * Decimal("0.0005")
    assert expense == 18 * len(names)
    illustrations.append({
        "changed_symbols": names, "before": before[0], "after": after[0],
        "gross_bps": gross_bps, "gross_target_notional_usd": str(usd),
        "changed_lines": orders, "illustrative_cost_usd": str(expense),
    })
result = {
    "pins": pins, "assumption": "One dollar per changed line plus 5 bp per side on target changes before adjusting for fees",
    "source": digest(Path(__file__).resolve()), "scenarios": illustrations, "market_rows": 0,
}
body = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode()
dest = ROOT / "Turnover.json"
if not dest.exists():
    with dest.open("xb") as out:
        out.write(body)
assert body == dest.read_bytes()
print(digest(dest), len(illustrations), "turnover cases")
