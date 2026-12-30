"""Proof-bound review after a candidate is copied. Artificial clock readings only."""
from decimal import Decimal
from pathlib import Path
import runpy
from types import SimpleNamespace as Record

HERE = Path(__file__).resolve().parent
T = 100_000_000_000


def setup(selector=None, source=None):
    common = runpy.run_path(str(HERE / "check.py"))
    supply = runpy.run_path(str(source or HERE.parents[1] / "opportunity/lead/reference_rate.py"))
    choose = runpy.run_path(str(selector or HERE.parent / "select_preview.py"))["reference_options"]
    guards = common["guards"]()
    require = common["require"]

    def trial(limiting="pool", *, previous=0, earlier="both"):
        book, c = common["fixture"]()
        book.update(execution="real", protective_stops_active=False)
        c.migration_source = "Solana finalized · PumpSwap"
        c.observed_at = 910.5 if limiting == "pool" else 999.
        c.migration_at = 910.5 if limiting == "migration" else 999.
        stamp = supply["Stamp"]
        wall = 999. if previous else 1000.
        tick = T - previous
        price = stamp(wall, tick, 0, 59.5 if limiting == "rate" else 0.)
        mint = stamp(wall, tick, 0, 29.5 if limiting == "mint" else 0.)
        if earlier == "mint":
            price = stamp(1000., T, 0, 0.)
        elif earlier == "price":
            mint = stamp(1000., T, 0, 0.)
        proof = supply["capture"](c, cycle=5, slot=1000, block=1000, raw_usdc=Decimal(".9999"),
                                  price_clock=price, mint_clock=mint)
        require(proof is not None, "malformed fixture")
        clock, callbacks = [1000., T], []
        options = choose(book, c, .50, mode="live", watching=True, disarmed=lambda: True,
                         cycle=5, proof=proof, clock=lambda: tuple(clock),
                         reference_usdc=supply["reference_usdc"], eligible=guards["eligible"],
                         priced=guards["priced"], on_selected=callbacks.append)
        if not options:
            require(not callbacks, "selection callback leaked")
            return None
        require(options["usdc"] == .9999 and options["preview"] is True and len(callbacks) == 1,
                "unbound rate or callback")
        copied = Record(**vars(c), entry_quote_raw=500000, quote_usdc_price=.9999)
        require(copied is not c, "copy not exercised")

        def review(wall=1000., elapsed=0, *, end_wall=None, end_elapsed=None, **changes):
            clock[:] = [wall if end_wall is None else end_wall,
                        T + (elapsed if end_elapsed is None else end_elapsed)]
            row = Record(**(vars(copied) | changes))
            return callbacks[0](row, wall, T + elapsed) is True
        return review
    return trial, require


def check():
    trial, require = setup()
    valid = refused = 0
    for limiting in ("pool", "migration", "mint", "rate"):
        review = trial(limiting)
        require(review is not None, "selection refused")
        for elapsed in (0, 0, 499_999_999, 500_000_000, 500_000_000):
            require(review(elapsed=elapsed), ("valid repeat or exact boundary", limiting))
            valid += 1
        require(not review(elapsed=500_000_001), ("one ns late", limiting))
        refused += 1
        for case in (dict(wall=1000.500000001), dict(wall=1000.5, elapsed=500_000_000, end_elapsed=500_000_001),
                     dict(wall=1000.5, elapsed=500_000_000, end_wall=1000.500000001),
                     dict(elapsed=499_999_999, end_elapsed=499_999_998), dict(wall=1000.1, end_wall=1000.09)):
            require(not trial(limiting)(**case), ("review no longer valid", limiting, case))
            refused += 1
    for changes in (dict(entry_quote_raw=500001), dict(entry_quote_raw=500000.0), dict(quote_usdc_price=.997),
                    dict(quote_usdc_price=None), dict(mint_decimals=7), dict(pair="other"),
                    dict(price=.020001), dict(observed_at=911.), dict(migration_at=998.)):
        require(not trial()(**changes), ("altered review", changes))
        refused += 1
    return dict(valid=valid, refused=refused, distinct_ages=4, real_requests=0)


if __name__ == "__main__":
    print(check())
