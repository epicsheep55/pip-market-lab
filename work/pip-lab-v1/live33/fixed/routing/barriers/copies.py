"""Separate the identity required at a read from the data required at review."""

from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace as NS


HERE = Path(__file__).resolve().parent
P = run_path(str(HERE / "transitions.py"))
PROOF = P["PROOF"]
WALL, TICK = P["WALL"], P["TICK"]
require = P["require"]


def selection(choose, amount, **updates):
    token = NS(**(P["P"]["TOKEN"] | {"amount": amount}))
    stamp = PROOF["Stamp"](WALL, TICK, 0, 0)
    evidence = PROOF["capture"](token, cycle=12, slot=3000, block=3003,
                                raw_usdc=Decimal("1.0"), price_clock=stamp, mint_clock=stamp)
    guards = []
    args = dict(mode="live", watching=True, disarmed=lambda: True, cycle=12, proof=evidence,
                clock=lambda: (WALL, TICK), reference_usdc=PROOF["reference_usdc"],
                eligible=P["OLD"].__globals__["eligible"], priced=P["OLD"].__globals__["priced"],
                on_selected=guards.append)
    options = choose(deepcopy(P["P"]["BASE"]), token, amount, **(args | updates))
    return token, options, guards


def check():
    choose = run_path(str(P["PROPOSED"]))["reference_options"]
    positives = rejected = 0
    for cents in range(50, 101):
        amount = cents/100
        raw = cents*10_000
        token, options, registered = selection(choose, amount)
        require(options is not None and len(registered) == 1, "Expected one guard")
        dispatch, review = options["reference_guard"], registered[0]
        rate = options["usdc"]
        require(rate == 1 and dispatch(token, rate) is True, "Selected token rejected")
        require(dispatch(deepcopy(token), rate) is False, "Request accepted a copied candidate")
        require(dispatch(token, .9998) is False, "Request accepted the stored rate")
        require(review(deepcopy(token), WALL, TICK) is False, "An unpriced candidate gained coverage")
        bound = vars(token) | dict(entry_quote_raw=raw, quote_usdc_price=rate, quote_full=True,
                                   quote_status="verified")
        candidate = NS(**deepcopy(bound))
        require(dispatch(candidate, rate) is False, "Request allowed a replacement with a pair")
        require(review(candidate, WALL, TICK) is True, "Review rejected the verified copy")
        enriched = NS(**(bound | {"x_status": "synthetic"}))
        require(review(enriched, WALL, TICK) is True, "Review rejected a social-only change")
        positives += 2
        for field, values in (
            ("entry_quote_raw", [raw-1, raw+1, float(raw), str(raw), True, None]),
            ("quote_usdc_price", [.9998, 1.000001, True, "1.0", None]),
            ("mint_decimals", [5, 7, 6.0, True, None]),
            ("price", [token.price + 1e-9, 0, None]),
            ("mint", ["replacement"]), ("pair", ["other"]),
            ("quote_mint", ["USDC"]), ("token_program", ["extended"]),
            ("mint_check", ["unverified"]), ("contract_safe", [False]),
            ("migration_verified", [False]), ("migration_pool", ["other"]),
            ("migration_source", ["unknown"]),
        ):
            for value in values:
                altered = NS(**(bound | {field: value}))
                require(review(altered, WALL, TICK) is False, f"Changed {field} accepted")
                rejected += 1
        for field in ("entry_quote_raw", "quote_usdc_price"):
            incomplete = NS(**{k: v for k, v in bound.items() if k != field})
            require(review(incomplete, WALL, TICK) is False, f"Missing {field} accepted")
            rejected += 1
    failures = ({"proof": None}, {"cycle": 13}, {"disarmed": lambda: False},
                {"watching": False}, {"mode": "paper"})
    for changes in failures:
        _, options, callbacks = selection(choose, .75, **changes)
        require(options is None and callbacks == [], "Rejected preflight registered review authority")
    return dict(amounts=51, faithful_reviews=positives, changed_reviews_rejected=rejected,
                copied_dispatches_rejected=102, old_dispatch_rates_rejected=51,
                unpriced_reviews_rejected=51, failed_preflights_unregistered=len(failures))
