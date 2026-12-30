"""Independent synthetic wall/monotonic timing tests. Uses real offline proof functions."""
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import runpy


HERE = Path(__file__).resolve().parent
ORIGINAL = HERE / "selector_v3.txt"
PIN = "f3fd968edf2b8e2c1aab34a3ef271bf7b22828e16fcdcaf38046a2b26315891d"
SUPPLY = HERE.parents[1] / "opportunity/lead"
ORIGINAL_SUPPLY = SUPPLY / "third/reference_rate.py"
SUPPLY_PIN = "be9b08682398f9384b8e23516e9bde22ca39cb85bab9dff3004bcaa877e3cc0e"
TICK = 100_000_000_000
WALL = 1000.


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def replay(selector):
    original = runpy.run_path(str(HERE / "check.py"))
    ns = original["guards"]()
    source = ORIGINAL_SUPPLY if selector == ORIGINAL else SUPPLY / "reference_rate.py"
    if source == ORIGINAL_SUPPLY:
        require(sha256(source.read_bytes()).hexdigest() == SUPPLY_PIN, "original proof changed")
    supply = runpy.run_path(str(source))
    choose = runpy.run_path(str(selector))["reference_options"]
    book, token = original["fixture"]()
    book.update(execution="real", protective_stops_active=False)
    token.migration_source = "Solana finalized · PumpSwap"

    def start(field, stamp=910.5, anchor=WALL):
        token.observed_at = token.migration_at = anchor - 1
        setattr(token, field, stamp)
        receipt = supply["Stamp"](anchor - 1, TICK - 1_000_000_000, 0, 0.)
        proof = supply["capture"](token, cycle=5, slot=1000, block=1000, raw_usdc=Decimal(".9999"),
                                  price_clock=receipt, mint_clock=receipt)
        require(proof is not None, "missing current rate")
        clock = [anchor, TICK]
        options = choose(book, token, .50, mode="live", watching=True, disarmed=lambda: True,
                         cycle=5, proof=proof, clock=lambda: tuple(clock),
                         reference_usdc=supply["reference_usdc"], eligible=ns["eligible"], priced=ns["priced"])
        def at(wall, tick):
            clock[:] = [wall, TICK + tick]
            return options["reference_guard"](token, .9999) is True
        return at if options else None
    return start


def baseline():
    require(sha256(ORIGINAL.read_bytes()).hexdigest() == PIN, "v3 changed")
    start = replay(ORIGINAL)
    observed = {}
    for field in ("observed_at", "migration_at"):
        cases = dict(wall_stall=(WALL, 1_000_000_000), wall_back=(999.99, 1),
                     tick_back=(WALL, -1), both_late=(1001., 1_000_000_000))
        result = {label: start(field)(*clocks) for label, clocks in cases.items()}
        require(result == dict(wall_stall=True, wall_back=True, tick_back=True, both_late=False),
                ("v3 witness changed", field, result))
        observed[field] = result
    return observed


def challenge(selector):
    start = replay(selector)
    results = {}
    # Integer time deltas distinguish the first nanosecond over the limit from
    # exact equality even when adding that delta to an epoch float would lose it.
    probes = {
        "initial": (1000., 0, True),
        "tick_before": (1000., 499_999_999, True),
        "tick_equal": (1000., 500_000_000, True),
        "tick_late": (1000., 500_000_001, False),
        "tick_dominates": (1000.125, 500_000_001, False),
        "wall_before": (1000.499999999, 0, True),
        "wall_equal": (1000.5, 0, True),
        "wall_late": (1000.500000001, 0, False),
        "wall_dominates": (1000.500000001, 70, False),
        "both_equal": (1000.5, 500_000_000, True),
        "wall_back": (999.99, 1, False),
        "tick_back": (1000., -1, False),
        "both_back": (999.99, -1, False),
        "missing_wall": (None, 0, False),
        "invalid_wall": (float("nan"), 0, False),
    }
    for field in ("observed_at", "migration_at"):
        for label, (wall, tick, expected) in probes.items():
            run = start(field)
            actual = run is not None and run(wall, tick)
            results[field + "/" + label] = (actual, expected)
        for name, wall, tick in (("later_wall_back", 1000.1, 250_000_000),
                                ("later_tick_back", 1000.25, 199_999_999)):
            run = start(field)
            require(run and run(1000.2, 200_000_000), "valid intermediate step")
            results[field + "/" + name] = (run(wall, tick), False)
        for stamp, expected in ((910., True), (909.999999999, False), (1000.000000001, False)):
            results[f"{field}/select_{stamp}"] = (start(field, stamp=stamp) is not None, expected)
        for epoch in (1_800_000_000., 1_800_000_000.125):
            for elapsed in (499_999_999, 500_000_000, 500_000_001):
                run = start(field, stamp=epoch - 89.5, anchor=epoch)
                require(run is not None, "valid epoch control")
                results[f"{field}/{epoch}/{elapsed}"] = (run(epoch, elapsed), elapsed <= 500_000_000)
    return results


def check():
    baseline()
    original = challenge(ORIGINAL)
    original_errors = sum(got and not expected for got, expected in original.values())
    require(original_errors == 18 and len(original) == 52, "original matrix changed")
    revised = challenge(HERE.parent / "select_preview.py")
    require(original.keys() == revised.keys(), "different comparisons")
    mismatch = [k for k, (got, expected) in revised.items() if got != expected]
    require(not mismatch, ("queue age disagreements", mismatch))
    return dict(original_invalid_acceptances=original_errors,
                revised_cases=len(revised), revised_valid=sum(a for a, _ in revised.values()),
                revised_rejected=sum(not a for a, _ in revised.values()), provider_calls=0)


if __name__ == "__main__":
    print(check())
