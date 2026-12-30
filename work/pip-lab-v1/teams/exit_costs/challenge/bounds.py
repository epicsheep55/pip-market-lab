"""Independent rational checks. All amounts are invented or historical, never live."""
from fractions import Fraction as F
from hashlib import sha256
import json
from math import ceil, floor
from pathlib import Path


APP = Path(__file__).resolve().parents[5] / "outputs" / "crypto_consensus"
SOURCE = {
    "core/limits.py": ['capital * Decimal(".05")', 'rounding=ROUND_CEILING',
                       'capital * Decimal(".10")', 'rounding=ROUND_DOWN'],
    "live/preflight.py": ["FEE_CAP = 50_000", "RENT_CAP = 5_000_000", "GAS_RESERVE = 1_000_000",
                          "for size in sizes.values()), 0, RENT_CAP)", "sol - rent - cost"],
    "live/exchange.py": ["SLIPPAGE = 75", "sizes = (ata_size(TOKEN_PROGRAM), ata_size(program))",
                         "reserve = sum(amounts[n] for n in sizes)", "dst, src, route.minimum"],
    "live/routes.py": ["minimum == (out * (10000 - slippage_bps) + 9999) // 10000"],
    "live/admission.py": ["FEE_CAP + RENT_CAP", "FEE_CAP + rent", "0 <= rent <= RENT_CAP",
                          "GAS_RESERVE + 3 * FEE_CAP * count", '>= debit * D(".95")',
                          "min(worst, max_mark, proceeds)", 'net_exit > cost * D(".85")'],
    "live/book.py": ['value <= cost * D(".85")', 'D(lot["high"]) * D(".9")',
                     'value >= cost * D("1.2")', 'value >= cost * D("1.4")',
                     'max(1, lot["raw"] // 2)', 'net * lot["original"] >=',
                     '"basis": str(amount - sol_delta)', "pnl = amount + sol_delta - (before - _cost(lot))"],
}


def need(test, name):
    if not test:
        raise ValueError(name)


def source_receipts():
    checks = {}
    for path, needles in SOURCE.items():
        blob = (APP / path).read_bytes()
        body = blob.decode("utf-8-sig")
        for key in needles:
            _, found, body = body.partition(key)
            need(bool(found), (path, key))
        checks[path] = sha256(blob).hexdigest()
    return checks


def minimum(quoted):
    """Subtract the largest whole-unit haircut that does not exceed 75 bp."""
    return quoted - (3 * quoted // 400)


def quote_for(target):
    """Integer binary search independently inverts the protocol minimum."""
    lo, hi = 0, 2 * target
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if minimum(mid) >= target:
            hi = mid
        else:
            lo = mid
    need(minimum(hi) == target and minimum(hi-1) < target, "quote boundary")
    return hi


def check():
    # Microdollars throughout, except for the two native-token prices.
    lower, upper = ceil(828 * F(1, 20)) * 10000, floor(828 * F(1, 10)) * 10000
    need((lower, upper) == (420000, 820000), "cent rounding")
    ceiling = F((upper - lower) * 1000, 5050000)
    need(F("79.20") < ceiling < F("79.21"), "reserve crossing")
    fee = F("61.29") * 50
    recovery = ceil(620000 * F(95, 100) + 2 * fee)
    need(recovery == 595129, "recovery")
    # Strict stop boundary, isolated from other route and voting gates.
    basis = F(500000 + 3000 + 60000)
    required = F(85, 100) * basis + 3000
    need(required == 481550 and required - 6000 >= 475000, "equality fixture")
    acceptable = [r for r in (481549, 481550, 481551) if min(r, 485000) > required]
    need(acceptable == [481551], "strict 85 percent inequality")
    need(minimum(1001) == 994 and minimum(400) == 397, "upward route rounding")
    # Fixed illustrative 620,000 input, 10 raw units and no new deposits.
    cost = 620000 + fee
    thresholds = []
    unsold = 10
    for multiple in (F(6, 5), F(7, 5)):
        sold = max(1, unsold // 2)
        threshold = multiple * cost * sold / 10
        required_minimum = ceil(threshold + fee)
        need(ceil(threshold) - fee < threshold, "mark alone should fail")
        need(required_minimum - 1 - fee < threshold <= required_minimum - fee, "net floor")
        thresholds.append(dict(sold=sold, minimum=required_minimum, quote=quote_for(required_minimum)))
        unsold -= sold
    need(unsold == 3, "residual units")
    return {
        "scope": "Synthetic boundaries only, no route, receipt or performance claim.",
        "source_sha256": source_receipts(),
        "reserve": {"first_rejected_whole_cent_usd": "79.21", "inclusive_maximum_usd_ratio": str(ceiling)},
        "recovery_micro": recovery,
        "strict_equality_scenario": {"equality_blocked_micro": int(required),
                                    "first_permitted_micro": acceptable[0], "quote": quote_for(acceptable[0])},
        "partial_exit_scenario": {"tiers": thresholds, "remaining_raw": unsold},
    }


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
