"""Pure second reader for a PIP-622 ordinary, unfunded, disconnected ballot.

No app imports, callbacks, external data, logging, persistent state or I/O.
The caller supplies the exact token, plan, decision and time used by the engine.
Original quote bodies, issuer aliases and the retrospective review are separate.
"""
from fractions import Fraction
from hashlib import sha256


_ROLES = (
    "WHALE_TRACKER", "DEV_WATCHER", "RUG_GUARD", "X_SENTIMENT",
    "VOLUME_ANALYST", "LIQUIDITY_WARDEN", "TG_SCANNER", "MIGRATION",
    "POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER", "MACRO_CHIEF",
)
_VETO = ("RUG_GUARD", "MACRO_CHIEF")
_REFERENCE_NO = frozenset(("POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER"))
_ISSUES = (
    "bad prior", "adverse", "dumping", "rug linked", "confirmed dump",
    "liquidity flagged", "high risk", "issuer sale", "deployer risk",
    "creator sale", "creator sold", "flagged prior", "unresolved project risk",
    "still active", "prior launches flagged", "invalid prior risk flag",
    "confirmed warning retained", "issuer_warning", "issuer_scope_unknown",
    "issuer_alias_unresolved",
)
_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
# Only public denomination and token-program constants from the staged reader.
_DENOMINATIONS = frozenset((
    "f249bbf137c2e667140519a7e8db0c5ff45a3cb7ad0b26a5ab828657a6c83e24",
    "d77cf5c8a1c79d6b78408a3f545dea88441790fb0245268398f1d09455e29b18",
))
_PROGRAMS = {
    "06999b8576fcb62a40a8d20f785fc4ebefefb25ac11415a8ad1e99415edfb976":
        "verified · restricted routes",
    "3df99733e34ba92be4040448ef74357301e4e05f072dad52fc401f17e9834285":
        "verified",
}


def _require(predicate):
    if not predicate:
        raise ValueError("reference evidence conflict")


def _number(x, low=0, high=1e20):
    return type(x) in (int, float) and low <= x <= high


def _count(x, low=0, high=1_000_000_000):
    return type(x) is int and low <= x <= high


def _recent(stamp, now, seconds):
    return _number(stamp) and 0 < stamp <= now and now - stamp <= seconds


def _key(s):
    _require(type(s) is str and 32 <= len(s) <= 44 and s.isascii())
    n = 0
    for char in s:
        digit = _B58.find(char)
        _require(digit >= 0)
        n = n * 58 + digit
    _require(n > 0 and len(s) - len(s.lstrip("1")) + (n.bit_length() + 7) // 8 == 32)
    return sha256(s.encode("ascii")).hexdigest()


def _book(book):
    fixed = dict(mode="live", execution="real", risk_mode="fixed", cash=10., equity=10.,
                 budget=10., connected=False, armed=False, authorized=False, pending=False,
                 funded=False, stale=[], reference_only=True, positions=[], halt_until=0,
                 protective_stops_active=False)
    _require(type(book) is dict and book.keys() == fixed.keys())
    for field, expected in fixed.items():
        value = book[field]
        _require(type(value) is type(expected) and value == expected)


def _plan(c, p):
    calm = (_number(c.btc_change_pct, -2, 100) and _number(c.sol_change_pct, -3, 100)
            and _number(c.volatility_pct, 0, 12))
    depth = c.liquidity_usd
    size = 500000
    if calm and _number(depth, 50000):
        size = 1000000 if depth >= 100000 and _number(c.whale_wallets, 3) else 750000
    fee = 20000 if calm else 30000
    usd = size / 1_000_000
    slip = 100.0 if not _number(depth, 1) else round((100 * usd) / (depth / 2 + usd) + .10, 5)
    _require(all(type(x) is float for x in (p.amount, p.gas_usd, p.fee_pct, p.slippage_pct)))
    _require(p.amount == usd and p.gas_usd == fee / 1_000_000 and
             p.fee_pct == .30 and p.slippage_pct == slip)
    return size, fee


def _ballot(token, plan, decision):
    bind = decision.binding
    _require(type(bind) is tuple and len(bind) == 2 and bind[0] is token and bind[1] is plan)
    _require(type(decision.faults) is tuple and not decision.faults)
    _require(type(decision.votes) is tuple and len(decision.votes) == len(_ROLES))
    positive = set()
    for name, vote in zip(_ROLES, decision.votes, strict=True):
        _require(type(vote) is dict and vote.keys() == {"agent", "vote", "confidence", "reason"})
        _require(type(vote["agent"]) is str and vote["agent"] == name)
        _require(type(vote["vote"]) is str and vote["vote"] in ("YES", "NO"))
        _require(_count(vote["confidence"], 0, 100))
        _require(type(vote["reason"]) is str and 0 < len(vote["reason"]) <= 512
                 and bool(vote["reason"].strip()))
        if vote["vote"] == "YES":
            positive.add(name)
    _require(not _REFERENCE_NO.intersection(positive))
    vetoes = tuple(name for name in _VETO if name not in positive)
    _require(type(decision.yes) is int and decision.yes == len(positive))
    _require(type(decision.vetoes) is tuple and decision.vetoes == vetoes)
    _require(decision.approved is False and not (len(positive) >= 10 and not vetoes))
    return positive


def _scope(c):
    _require(c.source == "live" and c.dex_id == "pumpswap" and _number(c.price, 1e-20))
    _require(_key(c.quote_mint) in _DENOMINATIONS and c.mint != c.pair)
    for public_id in (c.mint, c.pair):
        digest = _key(public_id)
        _require(digest not in _DENOMINATIONS and digest not in _PROGRAMS)


def _issuer(c):
    creator = _key(c.creator)
    _require(creator not in _DENOMINATIONS and creator not in _PROGRAMS)
    _require(c.creator not in (c.mint, c.pair, c.quote_mint))
    _require(all(flag is None or _count(flag, 0, 0) for flag in (c.dev_rugs, c.dev_dumps)))
    _require(type(c.dev_status) is str and not any(s in c.dev_status.lower() for s in _ISSUES))


def _migration(c, now):
    _require(c.migration_verified is True and _recent(c.migration_at, now, 90))
    _require(c.migration_source == "Solana finalized · PumpSwap")
    _require(c.migration_mint == c.mint and c.migration_pool == c.pair)
    _require(_count(c.mint_decimals, 0, 18))
    program = _key(c.token_program)
    _require(program in _PROGRAMS and _PROGRAMS[program] == c.mint_check)


def _rug(c, now):
    _issuer(c)
    _require(_recent(c.observed_at, now, 120) and _recent(c.audit_at, now, 600))
    _require(c.contract_safe is True and c.mint_disabled is True and c.freeze_disabled is True)
    _require(_number(c.largest_pct, 1e-12, 10) and _number(c.top10_pct, 1e-12, 40))
    _require(c.largest_pct <= c.top10_pct <= 10 * c.largest_pct + 1e-6)
    _require(_number(c.liquidity_usd, 25000) and _number(c.lp_locked_pct, 99, 100)
             and _number(c.age_minutes, 10))
    _require(_count(c.seller_wallets, 1) and _recent(c.sale_at, now, 120)
             and _recent(c.flow_at, now, 120) and c.sale_at <= c.flow_at)


def _pair(c, now, size):
    # Only 50 cents can enter this prospective public comparison.
    _require(size == 500000 and c.quote_full is True and c.quote_status == "verified")
    _require(c.quote_mint_in_scope == c.mint and c.quote_pool == c.pair)
    _require(_recent(c.quote_at, now, 60) and _recent(c.exit_quote_at, now, 60)
             and 0 <= c.exit_quote_at - c.quote_at <= 12)
    _require(all(_count(n, 1, (1 << 64)-1) for n in
                 (c.entry_quote_raw, c.tokens_quote_raw, c.return_quote_raw)))
    _require(c.entry_quote_raw == size and _number(c.impact_pct, 0, 1))
    _require(_number(c.quote_usdc_price, .995, 1.005) and _count(c.mint_decimals, 0, 18))
    rate = Fraction(str(c.quote_usdc_price))
    # Minima must already fit both bands. Nominal prices and economic origin
    # still require the independent route reader and original bodies.
    lot_usd = Fraction(str(c.price)) * c.tokens_quote_raw * 1_000_000 / (10 ** c.mint_decimals)
    _require(97 * size * rate <= 100 * lot_usd <= 103 * size * rate)
    _require(97 * lot_usd <= 100 * c.return_quote_raw * rate <= 103 * lot_usd)
    return rate


def _macro(c, now, size, fee, rate):
    _issuer(c)
    _require(_recent(c.macro_at, now, 600) and _number(c.btc_change_pct, -100, 1000)
             and _number(c.sol_change_pct, -100, 1000) and _number(c.volatility_pct, 0, 1000))
    _require(c.btc_change_pct > -6 and c.sol_change_pct > -10 and c.volatility_pct < 20)
    if c.migration_verified is not None:
        _migration(c, now)
    net = c.return_quote_raw * min(1, rate) - 2 * fee
    debit = size * max(1, rate)
    _require(100 * net >= 95 * debit)


def _check(token, plan, decision, now, book):
    _require(_number(now, 1e-9, 253402300799))
    _book(book)
    size, fee = _plan(token, plan)
    support = _ballot(token, plan, decision)
    # The reduced study retains no positive creator/social samples or
    # participant count. A positive on those roles contradicts that scope.
    _require(support <= {"RUG_GUARD", "MIGRATION", "MACRO_CHIEF", "LIQUIDITY_WARDEN"})
    if support:
        _scope(token)
    if "MIGRATION" in support:
        _migration(token, now)
    if "RUG_GUARD" in support:
        _rug(token, now)
    if "LIQUIDITY_WARDEN" in support or "MACRO_CHIEF" in support:
        rate = _pair(token, now, size)
        if "LIQUIDITY_WARDEN" in support:
            _require(_number(token.lp_locked_pct, 99, 100) and
                     _number(token.liquidity_usd, 25000) and _number(plan.slippage_pct, 0, 1))
        if "MACRO_CHIEF" in support:
            _macro(token, now, size, fee, rate)
    return {"migration": "MIGRATION" in support, "rug": "RUG_GUARD" in support,
            "macro": "MACRO_CHIEF" in support, "amount": size, "yes": len(support)}


def validate(token, plan, decision, now: float, book: dict) -> dict:
    """Return only anonymous aggregate facts. A refusal never becomes support."""
    try:
        return _check(token, plan, decision, now, book)
    except (ValueError, TypeError, AttributeError, ArithmeticError, LookupError):
        raise ValueError("reference evidence conflict") from None
