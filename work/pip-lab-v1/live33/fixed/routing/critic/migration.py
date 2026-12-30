"""An earlier migration ages from both headers. A later one cannot refresh a stale pool."""
from decimal import Decimal
from pathlib import Path
import runpy
from types import SimpleNamespace


HERE = Path(__file__).resolve().parent
T = 100_000_000_000
LIMIT = 1_500_000_000  # Stamp 910.5 was already 88.5s old at header wall time 999.


def check():
    common = runpy.run_path(str(HERE / "check.py"))
    require, guards = common["require"], common["guards"]()
    supply = runpy.run_path(str(HERE.parents[1] / "opportunity/lead/reference_rate.py"))
    previous = runpy.run_path(str(HERE / "selector_v4.txt"))["reference_options"]
    current = runpy.run_path(str(HERE.parent / "select_preview.py"))["reference_options"]

    def attempt(selector, migration, dex, source, elapsed, review_delay):
        book, c = common["fixture"]()
        book.update(execution="real", protective_stops_active=False)
        c.migration_source = "Solana finalized · PumpSwap"
        c.migration_at, c.observed_at = migration, dex
        early = supply["Stamp"](999., T - elapsed, 0, 0.)
        other = supply["Stamp"](999.5, T - 500_000_000, 0, 0.)
        proof = supply["capture"](c, cycle=5, slot=1000, block=1000, raw_usdc=Decimal(".9999"),
                                  price_clock=other if source == "mint" else early,
                                  mint_clock=other if source == "price" else early)
        require(proof is not None, "bad proof")
        clock, handles = [1000., T], []
        out = selector(book, c, .50, mode="live", watching=True, disarmed=lambda: True,
                       cycle=5, proof=proof, clock=lambda: tuple(clock),
                       reference_usdc=supply["reference_usdc"], eligible=guards["eligible"],
                       priced=guards["priced"], on_selected=handles.append)
        if out is None:
            require(not review_delay and not handles, "refused before exact edge or leaked callback")
            return False
        require(len(handles) == 1 and out["reference_guard"](c, .9999) is True, "bad selection")
        copy = SimpleNamespace(**vars(c), entry_quote_raw=500000, quote_usdc_price=.9999)
        clock[1] += review_delay
        result = handles[0](copy, *clock)
        require(type(result) is bool and (review_delay or result), "inconsistent review")
        return result

    cases = [(1_000_000_000, 0), (LIMIT - 1, 0), (LIMIT, 0), (LIMIT + 1, 0),
             (5_000_000_000, 0), (LIMIT, 1)]
    # The second header is never later than 999.5. Migration at 999.75 follows both.
    orders = [("migration_first", 910.5, 998.25),
              ("migration_last", 999.75, 998.25),
              ("migration_last_old_pool", 999.75, 910.5)]
    summary = {}
    for order, migration, dex in orders:
        accepted = missed = 0
        for source in ("price", "mint", "both"):
            for elapsed, delay in cases:
                args = migration, dex, source, elapsed, delay
                expected = min(migration, dex) > 910.5 or elapsed + delay <= LIMIT
                if order == "migration_first":
                    original = attempt(previous, *args)
                    require(original, "frozen failure changed")
                    missed += int(not expected)
                result = attempt(current, *args)
                require(result == expected, (order, source, elapsed, delay, result))
                accepted += int(result)
        summary[order] = dict(accepted=accepted, refused=18 - accepted)
        if order == "migration_first":
            require(missed == 9, "early migration regression was not reproduced")
            summary["original_invalid_acceptances"] = missed
    return dict(**summary, current_cases=54, real_requests=0)


if __name__ == "__main__":
    print(check())
