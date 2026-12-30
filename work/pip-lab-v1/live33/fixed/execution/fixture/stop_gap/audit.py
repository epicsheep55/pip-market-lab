"""Pure trial02 pre-route control. Caller supplies an isolated synthetic build and book."""
from copy import deepcopy
from dataclasses import replace
from decimal import Decimal

from agents.market import ENTRY_READY, entry_signal
from agents.proof import dev_complete, migration_problem, recent_sale, social_complete, volume_complete
from agents.risk import rug_issues
from agents.trade import make_plan
from core.models import Candidate
from data.market_checks import USDC, WSOL, mint_address
from data.migration import canonical_pump_address
from data.reference_rate import reference_usdc
from data.route_preview import eligible, priced
from data.select_preview import disconnected, reference_options


def check(build, book):
    before = deepcopy(book)
    assert disconnected(book, "live", True) and book["reference_only"] is True
    assert book["funded"] is False and book["cash"] == book["equity"] == 10
    now, tick = 1_700_000_000., 100_000_000_000
    c, proof = build(now, tick)
    assert type(c) is Candidate and c.quote_mint == USDC and c.dex_id == "pumpswap"
    assert mint_address(c.mint) and mint_address(c.pair) and len({c.mint, c.pair, WSOL, USDC}) == 4
    assert canonical_pump_address(c) is True and not migration_problem(c, now)
    assert not rug_issues(c, now) and recent_sale(c, now)
    assert entry_signal(c)[0] == ENTRY_READY
    assert c.quote_full is False and not any((c.quote_status, c.quote_pool, c.quote_mint_in_scope))
    assert all(getattr(c, field) is None for field in (
        "entry_quote_raw", "tokens_quote_raw", "return_quote_raw", "quote_usdc_price",
        "quote_at", "exit_quote_at", "impact_pct", "dev_at", "dev_rugs", "dev_dumps",
        "dev_prior_launches", "volume_windows", "volume_median_5m", "whale_wallets",
        "whale_net_usd", "x_at", "tg_at", "social_at"))
    assert not dev_complete(c, now) and not volume_complete(c, now)
    assert not any(social_complete(c, now, source) for source in ("x", "tg"))
    plan = make_plan(c, book)
    raw = Decimal(str(plan.amount)) * 1_000_000
    assert raw == 500_000 and c.price == 1. and c.mint_decimals == 6
    assert reference_usdc(c, proof, cycle=1, now=now, tick_ns=tick) == 1.
    assert eligible(c, now) and priced(c, 1.)

    def options(token=c, stamp=proof, pos=1, wall=now, ns=tick, disarmed=True):
        return reference_options(book, token, plan.amount, mode="live", watching=True,
                                 disarmed=lambda: disarmed, cycle=pos, proof=stamp,
                                 clock=lambda: (wall, ns), reference_usdc=reference_usdc,
                                 eligible=eligible, priced=priced)

    selected = options()
    assert selected["preview"] is True and selected["usdc"] == 1.
    guard = selected["reference_guard"]
    assert guard(c, 1.) and not guard(replace(c), 1.) and not guard(c, .999)
    second, second_proof = build(now, tick, position=9)
    assert options(second, second_proof, 9) and options(pos=9) is None
    assert options(disarmed=False) is None and options(stamp=None) is None
    assert options(ns=tick + 30_000_000_000)
    assert options(ns=tick + 30_000_000_001) is None
    assert options(wall=now+31) is None
    assert options(replace(c, migration_at=now-91)) is None
    assert options(replace(c, migration_source="Fictional migration")) is None
    assert options(replace(c, mint_decimals=7)) is None
    no_sale = replace(c, sale_at=None)
    no_chart = replace(c, closes=())
    assert not recent_sale(no_sale, now) and options(no_sale)
    assert entry_signal(no_chart)[0] != ENTRY_READY and options(no_chart)
    assert recent_sale(replace(c, sale_at=now-120), now)
    assert not recent_sale(replace(c, sale_at=now-120.001), now)
    assert not recent_sale(replace(c, sale_at=now, flow_at=now-1), now)
    for wall in (4, 253402300799):
        token, stamp = build(wall, tick)
        assert options(token, stamp, wall=wall)
    try:
        build(253402300799.5, tick)
    except ValueError:
        edge_state = "builder_rejected"
    else:
        raise AssertionError("builder admitted an epoch outside the selector window")
    assert book == before
    return dict(raw_usdc=int(raw), chart_ready=True, safety=True, recent_sale=True,
                canonical=True, preview_selected=True, previous_quote=False,
                positive_history=False, cycle_bound=True, mint_age_ns=30_000_000_000,
                selector_alone_checks_sale=False, selector_alone_checks_chart=False,
                upper_clock_edge=edge_state)
