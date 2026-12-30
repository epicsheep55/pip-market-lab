"""Counterfactual cash never creates an approved reference entry."""
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent


def _fixture():
    path = HERE.parents[2] / "costs" / "next" / "row.py"
    if sha256(path.read_bytes()).hexdigest() != "d0b376c4df3c8c66daace372b51030ecaea61420f1ea68f979d0107143b481d4":
        raise AssertionError("Costs fixture changed")
    return run_path(str(path))["fixture"]()


def boundary():
    row = _fixture()
    driver = run_path(str(HERE.parents[1] / "lead" / "risk_cases.py"))
    pair = row["pair"]
    ctx = driver["fixture"](quoted=True, liquidity=30000, returned=pair["sell_min"],
                            tokens_quote_raw=pair["buy_min"])
    from agents.trade import estimated_round_trip_ok
    votes = driver["evaluate"](ctx, True)
    locked = sorted(v["agent"] for v in votes if v["vote"] == "NO")
    ceiling = len(driver["AGENTS"]) - len(locked)
    if (locked != ["EXIT_MANAGER", "POSITION_SIZER", "SNIPER_EXEC"]
            or ceiling != 9 or driver["APPROVALS"] != 10):
        raise AssertionError("Reference limit changed")
    principal = Fraction(str(ctx.plan.amount)) * 10**6
    gas = Fraction(str(ctx.plan.gas_usd)) * 10**6
    best = principal - 2 * gas
    need = principal * Fraction(19, 20)
    if not (ctx.reference_only and principal == pair["size"] == 500000
            and gas == row["gas"] == 20000 and best == 460000 < need == 475000
            and pair["sell_min"] - 2 * gas == need
            and ctx.plan.slippage_pct >= 0 and ctx.plan.fee_pct >= 0
            and estimated_round_trip_ok(ctx.plan) is False):
        raise AssertionError("Cost bound or fixture changed")
    return dict(reference_ceiling=ceiling, required=driver["APPROVALS"], locked_no=locked,
                quoted_after_fees=int(need), planning_upper_bound=int(best), estimate_ok=False)


def challenge(synthetic, replay):
    row = _fixture()
    record = synthetic()
    sale = dict(row["sale"], at=7312)
    if not (record["review"] == dict(row, sale=None, due_at=7312)
            and record["purchase"] == dict(at=111, units=511138, spent=500000)
            and record["checks"] == [dict(at=3711, spot="1", sale=None),
                                     dict(at=7311, spot="1.087", sale=sale)]):
        raise AssertionError("Unrecognized timeline")
    # The ongoing marks are gross. Neither crosses the stop or first profit level.
    debit = 500000 + Fraction(60, 1000) * (754475 + 50000)
    for mark in record["checks"]:
        value = 511138 * Fraction(mark["spot"])
        if not 17 * debit < 20 * value < 24 * debit:
            raise AssertionError("Unexpected earlier trigger")
    cases = (
        ("matched", sale),
        ("missing", None),
        ("stale", dict(sale, at=sale["at"] - 61)),
        ("same_time_as_mark", dict(sale, at=7311)),
        ("late_by_one", dict(sale, at=7313)),
        ("short_lot", dict(sale, units=sale["units"] - 1)),
    )
    result = {}
    for name, replacement in cases:
        sample = deepcopy(record)
        sample["checks"][-1]["sale"] = deepcopy(replacement)
        out = replay(sample)
        h = out["hypothetical"]
        if not out["authorized_purchases"] == out["authorized_sales"] == out["credit"] == 0:
            raise AssertionError(("Fictitious authorization", name))
        closed = name == "matched"
        expected = dict(state="closed" if closed else "open",
                        remaining_usdc=6900000 + (551269 if closed else 0),
                        remaining_native=9195525 - (50000 if closed else 0),
                        locked=754475, paid_network=100000 if closed else 50000)
        if (h["ledger"] != expected or h["state"] != expected["state"]
                or (h["comparison"] is not None) != closed
                or h["units"] != (0 if closed else 511138)
                or h.get("settled_at") != (7312 if closed else None)):
            raise AssertionError(("Settlement, balance or missing-sale mismatch", name, h))
        result[name] = {"state": h["state"], "reason": h["reason"]}
    return dict(authorized_purchases=0, authorized_sales=0, cases=result,
                withheld_ledger=expected, outstanding_units=511138)


def run():
    path = HERE.parent / "lead" / "replay.py"
    if sha256(path.read_bytes()).hexdigest() != "a4bb063ae7e879c207b59b82355db40da9da17ce554e47a0cbcb20d623f864ac":
        raise AssertionError("Replay changed")
    module = run_path(str(path))
    return dict(synthetic=True, boundary=boundary(),
                accounting_only=challenge(module["synthetic"], module["replay"]))


def verify():
    actual = run()
    if actual != json.loads((HERE / "Withheld.json").read_text(encoding="utf-8")):
        raise AssertionError("Receipt changed")
    return actual


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
