"""PIP-375. Offline information loss in the saved nominal quote projection."""
import ast
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

STEPS = Path(__file__).resolve().parents[3] / "steps"
PINS = {
    "window/Rows.json": "81d49f7f978b99bd64f951aad278a314aad99205b63a84b20fdb329cc15f91e5",
    "window/read.py": "02dd7059a59f43c4b327493c3c4d99c96d2f3340e0b8a31e729b6bd1463eba97",
    "diagnosis/observe.py": "4220f3c7adf18fd59603d480eb9e21393ff790ff392779201bd6f7ee69610dae",
    "screen/strict/data/entry_quotes.py": "b9b7930a2aa183ee7655d90adf9adc81f5956e943dd484919183fa188eeaf496",
}


def pinned(path):
    raw = (STEPS / path).read_bytes()
    assert sha256(raw).hexdigest() == PINS[path], path
    return raw


def function(path, name):
    node, = [n for n in ast.parse(pinned(path)).body if getattr(n, "name", None) == name]
    return node


def synthetic(bridge, bps):
    # Invented exact-in paths with one audited token hop. Neither path represents a fill.
    charge = 500000 * bps // 10000
    gross = (482295 * 10000 + 9925) // 9926
    assert gross * 9926 // 10000 == 482295
    lot = 1000000 * 9926 // 10000
    return dict(buy=[(bridge, 500000 - charge, 800000), ("Pump.fun Amm", 800000, 1000000)],
                sale=[("Pump.fun Amm", lot, 700000), ("Raydium", 700000, gross)],
                feeMint="USDC", feeBps=bps, platformFee=dict(amount=charge))


def project(example):
    # Reproduce only the fields that could vary. Public status, voters and times held fixed.
    buy, sale = example["buy"], example["sale"]
    assert buy[0][0] in ("Raydium", "Raydium CLMM")
    assert buy[0][2] == buy[1][1] and sale[0][2] == sale[1][1]
    assert buy[1][2] * 9926 // 10000 == sale[0][1]
    p, gas = 500000, 30000
    assert p - buy[0][1] == example["platformFee"]["amount"] == p * example["feeBps"] // 10000
    back = sale[1][2] * 9926 // 10000
    threshold = (19 * p + 19) // 20 + 2 * gas
    assert back < threshold
    return dict(principal=p, amount=p, fee=gas, back=back, threshold=threshold,
                ceiling=(20 * back - 19 * p) // 40, base="SOL", quote=True,
                quote_reason="verified", macro_reason="cost", inferred="cost")


def check(rows):
    assert rows == json.loads(pinned("window/Rows.json")) and len(rows) == 179
    assert "d.annotate(log, r)" in ast.unparse(function("window/read.py", "project"))
    annotation = ast.unparse(function("diagnosis/observe.py", "annotate"))
    assert "log['plan']['gas_usd']" in annotation and "c['return_quote_raw']" in annotation
    source = "screen/strict/data/entry_quotes.py"
    metadata = ast.unparse(function(source, "_screen_metadata"))
    assert "data['routePlan']" in metadata and "data.get('platformFee')" in metadata
    enrich = function(source, "enrich_quotes")
    exposed, = [set(k.arg for k in n.keywords) for n in ast.walk(enrich)
                if isinstance(n, ast.Call) and any(k.arg == "return_quote_raw" for k in n.keywords)]
    unrecorded = {"routePlan", "platformFee", "feeMint", "feeBps", "priceImpactPct",
                  "candidateSwaps", "percent", "bps", "ammKey"}
    assert not exposed & unrecorded and {"tokens_quote_raw", "return_quote_raw"} <= exposed
    assert all(not set(r) & (unrecorded | {"tokens_quote_raw", "impact_pct"}) for r in rows)
    usable, = [r for r in rows if r["quote"]]
    assert usable["i"] == 132
    inputs = [synthetic(b, rate) for b, rate in product(("Raydium", "Raydium CLMM"), (0, 100))]
    assert len({json.dumps(x, sort_keys=True) for x in inputs}) == 4
    expected = project(inputs[0])
    assert all(project(x) == expected for x in inputs)
    assert all(usable[k] == v for k, v in expected.items())
    return dict(rows=len(rows), usable=1, row_index=132, raw_route_and_platform_fee_records=0,
                synthetic_paths=4, distinct_economic_projections=1,
                synthetic_buy_platform_amounts_micro_usdc=[0, 5000],
                reference_gas_per_side_micro_usd=usable["fee"], projected_back_micro_usdc=usable["back"],
                actual_platform_charge_known=False, strict_replay_supported=False,
                limitation="Synthetic arithmetic only. The archived gas allowance cannot identify a route or platform fee.")


if __name__ == "__main__":
    print(json.dumps(check(json.loads(pinned("window/Rows.json"))), sort_keys=True))
