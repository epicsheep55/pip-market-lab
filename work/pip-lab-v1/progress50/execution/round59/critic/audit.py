"""PIP-422. Synthetic input checks only. The extra guard can only withhold."""
from collections import Counter
from decimal import localcontext
from fractions import Fraction
from math import isfinite


def finite_number(v):
    return type(v) is int or (type(v) is float and isfinite(v))


def supplemental_hold(ctx):
    """Veto-only experiment. Never produce a ballot or override another NO."""
    t, p = ctx.token, ctx.plan
    if not finite_number(ctx.cash) or ctx.cash < 0:
        return "cash"
    if type(ctx.positions) is not int or ctx.positions < 0:
        return "positions"
    if not finite_number(p.amount) or not finite_number(ctx.equity):
        return "nonfinite"
    if type(t.entry_quote_raw) is not int or t.entry_quote_raw < 1:
        return "untyped entry"
    # Finite int/float only. Parsing the decimal spelling as a rational keeps
    # the same decimal interpretation without inheriting rounding precision.
    amount = Fraction(str(p.amount))
    if amount * 1_000_000 != t.entry_quote_raw:
        return "amount"
    if amount * 10 > Fraction(str(ctx.equity)):
        return "equity"
    if any(type(k) is not str or not k.strip() for k in
           (t.mint, t.pair, t.quote_pool, t.quote_mint_in_scope)) or t.mint == t.pair:
        return "identity"
    return ""


def check(fixture, vote):
    groups = Counter()
    guarded = Counter()
    def observe(ctx, group, expected, hold=None, role=None):
        result = vote(ctx) if role is None else vote(ctx, role)
        assert result["agent"] == (role or "MACRO_CHIEF")
        assert result["vote"] == expected, (group, groups[group], expected)
        groups[group] += 1
        if role is None:
            extra = supplemental_hold(ctx)
            if hold is not None:
                assert extra == hold, (group, hold)
            if expected == "YES" and extra:
                guarded[extra] += 1
        return result

    observe(fixture(), "valid_reference", "YES", "")
    # Missing fields are None, never attribute deletion. No text alone earns YES.
    for field in ("quote_full", "quote_pool", "quote_mint_in_scope", "quote_status",
                  "quote_at", "exit_quote_at", "entry_quote_raw", "tokens_quote_raw",
                  "return_quote_raw", "impact_pct"):
        ctx = fixture()
        setattr(ctx.token, field, None)
        observe(ctx, "missing_quote", "NO")
    for status in ("", "verified ", "Verified", "verified\u200b", "YES", "24h BTC +0.0%",
                   False, True, 0, 1, [], {}, ["verified"]):
        ctx = fixture()
        ctx.token.quote_status = status
        result = observe(ctx, "status_sentinels", "NO")
        if status is True:
            assert result["reason"] is True  # malformed reason is still a NO
    for field, bad in (("quote_full",1), ("quote_at",939), ("exit_quote_at",1001),
                       ("entry_quote_raw",500000.0), ("tokens_quote_raw",True),
                       ("tokens_quote_raw",2**64), ("return_quote_raw",0),
                       ("impact_pct",float("nan")), ("quote_usdc_price",float("inf")),
                       ("quote_usdc_price",.99499), ("impact_pct",1.0000000000000002)):
        ctx = fixture()
        setattr(ctx.token, field, bad)
        observe(ctx, "invalid_quote", "NO")
    for field, bad in (("btc_change_pct",-6), ("sol_change_pct",-10),
                       ("volatility_pct",20), ("macro_at",None)):
        ctx = fixture()
        setattr(ctx.token, field, bad)
        ctx.token.quote_full = False
        observe(ctx, "regime_without_price", "NO")

    ctx = fixture()
    ctx.token.migration_verified = None
    ctx.token.migration_pool = None
    ctx.token.migration_status = ""
    observe(ctx, "optional_migration", "YES", "")
    observe(ctx, "separate_migration", "NO", role="MIGRATION")
    ctx.token.migration_verified = True
    observe(ctx, "observed_mismatch", "NO")
    ctx = fixture()
    ctx.token.price = ctx.token.liquidity_usd = ctx.token.observed_at = None
    observe(ctx, "market_snapshot_missing_but_quote_present", "YES", "")
    ctx.token.tokens_quote_raw = 1
    observe(ctx, "unbound_positive_lot", "YES", "")
    ctx.token.tokens_quote_raw = 0
    observe(ctx, "unbound_zero_lot", "NO")

    for case in ("one_label", "integer_alias"):
        ctx = fixture()
        t = ctx.token
        if case == "one_label":
            t.pair = t.quote_pool = t.migration_pool = t.mint
        else:
            t.mint, t.quote_mint_in_scope, t.migration_mint = 1, True, True
        observe(ctx, "aliased_identity", "YES", "identity")
    for field, value, hold in (("cash", float("nan"), "cash"), ("cash", float("inf"), "cash"),
                               ("cash",True,"cash"), ("positions",float("nan"),"positions"),
                               ("positions",-1,"positions"), ("positions",False,"positions")):
        ctx = fixture()
        setattr(ctx, field, value)
        observe(ctx, "invalid_context", "YES", hold)
    for field, value in (("cash",.49999), ("positions",3), ("equity",float("nan"))):
        ctx = fixture()
        setattr(ctx, field, value)
        observe(ctx, "ordinary_bounds", "NO")

    for precision, verdict in ((28,"NO"), (5,"YES"), (28,"NO")):
        with localcontext(prec=precision):
            ctx = fixture()
            ctx.plan.amount = .500001
            observe(ctx, "one_micro_mismatch", verdict, "amount")
            ctx.plan.amount = .5
            observe(ctx, "exact_amount", "YES", "")
            ctx.token.quote_full = False
            observe(ctx, "still_requires_quote", "NO")
    return {"checks":sum(groups.values()), "groups":dict(groups), "supplemental_holds_on_yes":dict(guarded),
            "missing_quote_yes":0, "quantity_mismatch_at_precision_5":True,
            "optional_migration_macro_yes":True, "migration_voter_no":True,
            "reachable_live":None, "official_credit":0, "live_authority":False}
