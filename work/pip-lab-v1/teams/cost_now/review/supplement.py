"""Additional offline reconstruction, Python 3.12. Keep first review intact."""
from pathlib import Path
from hashlib import sha256
from fractions import Fraction
from math import ceil, floor
import json
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
PATH = "8000000/full/standard/seller"
P = 400_000
TRACKED = {}


def read(p):
    raw = p.read_bytes()
    TRACKED[p.relative_to(LAB).as_posix()] = sha256(raw).hexdigest()
    return raw


def historical():
    ledger = read(LAB / "sol_case/Ledger.json")
    summary = json.loads(read(LAB / "sol_case/Outcomes.json"))
    assert summary["ledger"] == sha256(ledger).hexdigest()
    rows = json.loads(ledger)[PATH]
    prior = summary["results"][PATH]
    assert prior["sales"] == len(rows) == 18 and prior["unresolved"] == 0
    lots = []
    previous_close = 0
    original_cash = prior["initial_cash"]
    original_event = 0
    for i, (decision, sale, stopped, q, buy_price, sell_price, received, cash, gas, net) in enumerate(rows):
        assert not stopped and previous_close <= decision and decision + 13 * 3600 == sale
        previous_close = sale
        assert buy_price % 1_000_000 == sell_price % 1_000_000 == 0
        e, x = buy_price // 1_000_000, sell_price // 1_000_000  # exact cents

        def prices(keep):
            units = P * 10 * keep // e
            return units, (units * x * keep) // 1_000_000_000

        assert prices(9_950) == (q, received)
        assert net == received - P - bill(21_000, e) - bill(21_000, x)
        original_cash += received - P
        original_event += net
        assert (cash, gas) == (original_cash, 10_000_000 - (i + 1) * 42_000)
        qty, output = prices(9_990)
        lots.append((e, x, output - P))
    assert original_event == prior["event"] and original_cash == prior["final_cash"]
    high = max(max(e, x) for e, x, _ in lots)

    def score(fee):
        profits = [gross - bill(fee, e) - bill(fee, x) for e, x, gross in lots]
        best = max(profits)
        assert best > 0
        after = sum(profits) - best
        failure = bill(fee, high)
        return {"lamports_each": fee, "all_net": sum(profits), "best": best,
                "without_best": after, "one_failure": failure, "stressed": after - failure}

    values = [score(f)["stressed"] for f in range(50_001)]
    assert all(u >= v for u, v in zip(values, values[1:]))
    positive = [i for i, v in enumerate(values) if v > 0]
    top = max(positive)
    assert positive == list(range(top + 1))
    details = [score(i) for i in sorted({0, 5_000, top, top + 1, 21_000, 50_000})]
    return {"as_recorded_event_microdollars": original_event, "n": len(lots), "original_size": P,
            "max_price_cents": high, "positive_fees_count": len(positive),
            "last_positive_lamports": top, "network_cost_cases": details,
            "matches_disclosed_claim": (top, values[top], values[top+1]) == (13_581, 4, -1)}


def bill(fee, cents):
    return -((-fee * cents) // 100_000)


def control():
    seal = json.loads(read(HERE.parent / "Freeze.json"))["files"]
    records = []
    for i in range(18):
        name = f"direct_hour/Part-{i:02}.json"
        if seal[name] is None:
            records.append(None)
            continue
        data = json.loads(read(LAB / name))
        assert TRACKED[name] == seal[name] and data["index"] == i
        wsol = data["observations"]["WSOL"]
        if i % 2:
            assert data["previous"] == (seal[f"direct_hour/Part-{i-1:02}.json"] or "missing")
            assert wsol["later"]["status"] == "unpriced"
            records.append("unpriced")
        else:
            assert wsol["buy"]["in_qty"] == 620_000 and wsol["immediate"]["status"] == "unpriced"
            records.append(wsol["buy"]["status"])
    return {"starts": records[::2], "later": records[1::2]}


def hypothetical():
    fee = Fraction(10_000 * 60, 1_000)
    reserve = Fraction(754_475 * 60, 1_000)
    retain, limit = Fraction(999, 1000), Fraction(9925, 10000)
    lot = floor(620_000 * 1_000 * retain / 60)
    min_lot = floor(lot * limit)
    sales = {}
    for q in (lot, min_lot):
        expected = floor(q * Fraction(6042, 100) * retain / 1_000)
        sales[str(q)] = {"expected_micro_usdc": expected, "minimum_micro_usdc": floor(expected * limit)}
    return {"exact_deposit_micros": str(reserve), "rounded_charge": ceil(reserve),
            "strict_liquid_exact": floor(620_000 + fee + reserve) + 1,
            "strict_liquid_rounded": 620_000 + int(fee) + ceil(reserve) + 1,
            "expected_lamports": lot, "minimum_lamports": min_lot, "sales": sales}


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12)
    read(HERE / "supplement.py")
    plan = read(HERE / "SupplementPlan.md")
    assert sha256(plan).hexdigest() == "52bc36ce891e9362f2369b2360120afe74fcab599bfb07eb0363bfc4c08f07f7"
    result = {"history": historical(), "coverage": control(), "hypothetical": hypothetical(),
              "inputs_sha256": TRACKED}
    raw = (json.dumps(result, indent=2) + "\n").encode("ascii")
    path = HERE / "Supplement.json"
    if sys.argv[1:] == ["record"]:
        with path.open("xb") as f:
            f.write(raw)
    elif sys.argv[1:] != ["check"]:
        raise SystemExit("Use record once or check to verify")
    assert raw == path.read_bytes()
    print(json.dumps({k: v for k, v in result.items() if k != "inputs_sha256"}, indent=2))
    print("Supplement SHA-256", sha256(raw).hexdigest())
