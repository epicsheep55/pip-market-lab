"""Independent PIP-208 arithmetic. Offline, fixed fixtures, no third-party modules."""
from fractions import Fraction as F
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
FROZEN = "5ca4804ee01aa0267eaa01f8db00fcbd090a963bfbc8e1280698195a65e3d3d6"
TICKET = 620_000  # micro-USDC, $1 per USDC
SOL = 60  # illustrative USDC per SOL, also constant dollar value of gas
BPS = 10_000
RATE = F(SOL, 1_000)  # microdollars per lamport
FEE = 5_000 * RATE
DEPOSIT = (128 + 165) * 2_575


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def decimal(x):
    return format(D(x.numerator) / D(x.denominator), ".9f")


def net(proceeds, costs):
    if proceeds is None:
        return None
    return F(proceeds) - TICKET - costs


def cell(bps, fixed):
    retain = BPS - bps
    raw_flat = F(TICKET * retain**2, BPS**2)
    # Solve for the break-even output with no rounding, then separately
    # search for strict gain with two floors and integer USDC units.
    break_even = (F(TICKET + fixed, raw_flat) - 1) * BPS
    assert net(raw_flat * (1 + break_even / BPS), fixed) == 0
    first = (TICKET + fixed) // 1 + 1
    assert net(first, fixed) > 0 >= net(first - 1, fixed)
    qty = TICKET * 1_000 * retain // (SOL * BPS)

    def out(move):
        return qty * SOL * (BPS + move) * retain // (1_000 * BPS**2)

    first_bps = next(move for move in range(2_000) if out(move) >= first)
    assert net(out(first_bps), fixed) > 0 >= net(out(first_bps - 1), fixed)
    assert out(0) <= raw_flat and raw_flat - out(0) < 1 + RATE
    assert net(None, fixed) is None
    return {
        "roundtrip_external_microdollars": decimal(fixed),
        "minimum_resale_for_strict_gain_micro_usdc": first,
        "continuous_flat_net_microdollars": decimal(net(raw_flat, fixed)),
        "continuous_break_even_bps": decimal(break_even),
        "whole_bps_first_strict_gain_after_rounding": first_bps,
        "entry_quantity_lamports": qty,
        "rounded_moves_bps": {
            str(m): {"output_micro_usdc": out(m), "net_microdollars": decimal(net(out(m), fixed))}
            for m in sorted({0, 30, 31, first_bps - 1, first_bps})
        },
        "unpriced_sale_net": net(None, fixed),
    }


def results():
    assert sys.version_info[:2] == (3, 12)
    assert digest(HERE / "Plan.md") == FROZEN
    paths = ["teams/price_room/README.md", "teams/affordable_path/README.md",
             "teams/venue_fit/README.md", "sol_cost/README.md", "direct_hour/Plan.md",
             "direct_hour/Summary-05.json", "fee_model/README.md"]
    evidence = {name: digest(LAB / name) for name in paths}
    coverage = json.loads((LAB / "direct_hour/Summary-05.json").read_bytes())["per_start"]
    wsol = [x["code"] for x in coverage if x["asset"] == "WSOL"]
    assert wsol == ["buy_other_pool"] * 3 + ["start_missing"] * 2
    fees = {
        "fixed_3100_each": 2 * 3_100,
        "base": 2 * FEE,
        "base_plus_processed_failure": 3 * FEE,
        "base_plus_separate_close_returning_deposit": 3 * FEE,
        "base_plus_unreturned_deposit_liquid_only": 2 * FEE + DEPOSIT * RATE,
    }
    rows = {k: {str(bps): cell(bps, v) for bps in [0, 10]} for k, v in fees.items()}
    assert rows["base_plus_processed_failure"] == rows["base_plus_separate_close_returning_deposit"]
    return {"local_sha256": {n: digest(HERE / n) for n in ["Plan.md", "Sources.md", "verify.py"]},
            "research_sha256": evidence, "early_WSOL_start_status": wsol,
            "deposit_lamports_stage_3": DEPOSIT, "deposit_microdollars": decimal(DEPOSIT * RATE),
            "base_microdollars": decimal(FEE), "roundtrip_difference_microdollars": decimal(6200 - 2 * FEE),
            "assumptions": {"principal_micro_usdc": TICKET, "dollars_per_sol_for_gas": SOL,
                            "usdc_parity": True, "observed_trades": 0}, "cases_by_per_leg_bps": rows}


if __name__ == "__main__":
    payload = (json.dumps(results(), indent=2, ensure_ascii=True) + "\n").encode("ascii")
    report = HERE / "Results.json"
    if sys.argv[1:] == ["record"]:
        with report.open("xb") as f:
            f.write(payload)
    elif sys.argv[1:] != ["check"]:
        raise SystemExit("Use record once or check to verify")
    assert payload == report.read_bytes()
    print("Verified 10 arithmetic cases, earliest strict gains and previous steps, 5 prior start statuses.")
    print("Results SHA-256", digest(report))
