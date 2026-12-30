"""Fixed-lot cost sensitivities. All money is in millionths of USD at parity."""
from fractions import Fraction as F
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
PARTS = {"churn": "screen", "impulse": "prepared", "range_room": "rent", "efficiency": "mark",
         "distance": "tracker", "breadth": "splits", "reversal": "reserve", "separation": "quotes"}
modules = {name: run_path(str(HERE / name / (src+".py"))) for name, src in PARTS.items()}
gas = modules["churn"]["gas"]
prepared = modules["impulse"]
deposits = modules["range_room"]
mark = modules["efficiency"]
fees = modules["breadth"]
reserves = modules["reversal"]["limits"]()
PRICES = (45, 60, 75)
PRINCIPAL, FLOOR, CEILING, REFERENCE = 500_000, 475_000, 50_000, 20_000


def evaluate(price, sale, rent, entry):
    """Isolated necessary checks at a supplied, hypothetical dollar price per SOL."""
    if (type(price) is not F or not F(1, 100) <= price <= 100_000
            or any(type(x) is not int for x in (sale, rent, entry))
            or not 0 < sale < 2**64 or not 0 <= rent <= 5_000_000 or not 0 < entry <= CEILING):
        raise ValueError("Invalid conditional amounts")
    charge = gas(price)
    debit = PRINCIPAL + (entry+rent)*price/1_000
    margin = mark["slack"](price, sale, rent, entry)
    return dict(reference=sale-2*REFERENCE >= FLOOR,
                scanner=charge <= 100_000 and sale-2*charge >= FLOOR,
                cap=debit <= 620_000, recovery=sale >= prepared["required"](price, entry, CEILING),
                mark=margin > 0, scanner_per_leg=charge, scanner_after_fees=sale-2*charge,
                debit=debit, prepared_recovery=sale-(entry+CEILING)*price/1_000,
                best_mark_margin=margin, initial_floor=price <= reserves["initial_floor"],
                measurement_needed=price > reserves["full_holds_50"])


def sale_limits(sale):
    """Upper limits for the two recovery tests and separate fee-payment sensitivities."""
    parts = {}
    for label, (entry, exit_fee) in fees["profiles"]().items():
        parts[label] = dict(entry_lamports=entry, exit_lamports=exit_fee,
                            prepared_max=prepared["limit"](sale, entry, CEILING),
                            paid_fee_only_max=prepared["limit"](sale, entry, exit_fee))
    return dict(sale=sale, reference_net=sale-2*REFERENCE,
                reference_meets_floor=sale-2*REFERENCE >= FLOOR,
                rounded_scanner_max=modules["churn"]["limit"](sale), fee_profiles=parts)


def setup_limits(sale):
    """Actual upper-bound mark uses the same 485,000 ceiling for all four study minima."""
    base = deposits["setups"]()
    tracker = modules["distance"]["scenarios"](base)
    result = []
    for name, rent in (base | tracker).items():
        for entry in (50_000, 21_000):
            result.append(dict(setup=name, rent_lamports=rent, entry_lamports=entry,
                               extra_tracker_rejected=name in tracker,
                               cap_inclusive=deposits["cap"](rent, entry),
                               mark_exclusive=mark["limit"](sale, rent, entry)))
    return result


def study():
    pairs = modules["separation"]["pairs"]()
    controls = dict(neutral=500_000, reference_boundary=515_000)
    quotes = pairs | controls
    if min(quotes.values()) < 485_000:
        raise ValueError("Recompute mark thresholds for a lower sale ceiling")
    grid = []
    for key, sale in pairs.items():
        for p in PRICES:
            price = F(p)
            for setup, rent in deposits["setups"]().items():
                for entry in (50_000, 21_000):
                    checks = evaluate(price, sale, rent, entry)
                    available, net = fees["cash"](price, sale, rent, entry, CEILING)
                    possible = all(checks[k] for k in ("scanner", "cap", "recovery", "mark", "initial_floor"))
                    grid.append(dict(quote=key, setup=setup, sol_scenario=p, entry_lamports=entry,
                                     checks=checks, spendable_with_ceiling_sale=available,
                                     net_with_ceiling_sale=net, arithmetic_only=possible))
    counts = dict(comparisons=len(grid), best_case_arithmetic=sum(row["arithmetic_only"] for row in grid),
                  requiring_measurement=sum(row["arithmetic_only"] and row["checks"]["measurement_needed"]
                                            for row in grid),
                  fails_best_mark=sum(not row["checks"]["mark"] for row in grid))
    return dict(illustrative_only=True, live_authority=False, verified_trades=0,
                funded_quotes_verified=0, actual_fees_verified=0, unit="micro-USD at par",
                limits_unit="USD per SOL", reserve_limits=reserves, counts=counts,
                sales={k: sale_limits(v) for k, v in quotes.items()},
                setups=setup_limits(min(quotes.values())), comparisons=grid)
