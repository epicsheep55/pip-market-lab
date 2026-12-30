"""Offline arithmetic for the staged $0.42–$0.82 balance profile.

Only caller-supplied values enter this module. It never fetches, signs or persists
anything. Quoted minima are a conditional fill convention, not proof of a fill.
See README.md for provenance, assumptions, exclusions and example scenarios.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal as D, ROUND_CEILING, localcontext
from functools import wraps

MICRO = 1_000_000
LAMPORTS = 1_000_000_000
FEE_CAP = 50_000                      # combined network + priority, per leg
GAS_RESERVE = 1_000_000
RENT_CAP = 5_000_000
SPL_DEPOSIT = 754_475
EXTENSION_DEPOSIT = 767_350
MIN_ENTRY = D(".42")
MAX_ENTRY = D(".82")
MAX_OPEN = 3
COOLDOWN = 300
FRESH = 30
TP1, TP2 = "TAKE_PROFIT_1", "TAKE_PROFIT_2"
HARD, TRAIL = "HARD_STOP", "TRAILING_STOP"
STOP = D(".85")
MULTIPLES = {TP1: D("1.20"), TP2: D("1.40")}


class Rejected(ValueError):
    """No fill is recorded when an input or guard fails."""


def _require(condition, code):
    if not condition:
        raise Rejected(code)


def _precise(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        with localcontext(prec=96):
            return function(*args, **kwargs)
    return wrapped


def _number(value, code="number", low=D("1e-20"), high=D("1e20")):
    _require(type(value) in (int, float, D, str), code)
    try:
        x = D(str(value))
    except ArithmeticError:
        raise Rejected(code) from None
    _require(x.is_finite() and low <= x <= high and len(x.as_tuple().digits) <= 40, code)
    return x


def _raw(value, code, low=1, high=2**64 - 1):
    _require(type(value) is int and low <= value <= high, code)
    return value


def _flags(*values):
    _require(all(type(x) is bool for x in values), "account_flags")


def _ceil(x):
    return int(x.to_integral_value(rounding=ROUND_CEILING))


@dataclass(frozen=True, slots=True)
class Terms:
    plan_raw: int
    principal_raw: int
    cap_usd: D
    sol_usd: D
    fee_lamports: int
    deposit_lamports: int
    basis_usd: D
    exit_fee_usd: D
    network_floor_raw: int
    stop_floor_raw: int
    best_stop_cushion_usd: D

    @property
    def reverse_floor_raw(self):
        """Necessary only. The marked minimum and the 97% ceiling also bind."""
        return max(self.network_floor_raw, self.stop_floor_raw)

    @property
    @_precise
    def break_even_raw(self):
        """Single full exit at the fee cap, without a deposit recovery."""
        return _ceil((self.basis_usd + self.exit_fee_usd) * MICRO)


@_precise
def size(plan, sol_usd, equity_usd, *, token_2022=True, new_token=True,
         new_wsol=True, fee=FEE_CAP) -> Terms:
    """Compute the exact principal, denominated at USDC = USD 1.

    'plan' is an already screened nominal dollar amount. Book additionally
    enforces cash, position, equity and native fee reserves before a purchase.
    """
    _flags(token_2022, new_token, new_wsol)
    _raw(fee, "fee", high=FEE_CAP)
    sol = _number(sol_usd, "sol_price", D(".01"), D("100000"))
    unit = sol / LAMPORTS
    cap = min(MAX_ENTRY, _number(equity_usd, "equity") / 10)
    p = _number(plan, "plan", MIN_ENTRY, MAX_ENTRY)
    _require(p * MICRO == int(p * MICRO), "plan_precision")
    # The full global reserve is always tested first, even for reuse.
    _require(MIN_ENTRY + (RENT_CAP + FEE_CAP) * unit <= cap, "full_reserve")
    token = EXTENSION_DEPOSIT if token_2022 else SPL_DEPOSIT
    # The measured *two-account* reservation is independent of actual creation.
    principal = min(int(p * MICRO), int((cap - (token + SPL_DEPOSIT + FEE_CAP) * unit) * MICRO))
    rent = token * new_token + SPL_DEPOSIT * new_wsol
    debit = D(principal) / MICRO
    basis = debit + (fee + rent) * unit
    exit_fee = FEE_CAP * unit
    network = _ceil((debit * D(".95") + (fee + FEE_CAP) * unit) * MICRO)
    stop = int((basis * STOP + exit_fee) * MICRO) + 1
    cushion = debit * D(".97") - exit_fee - basis * STOP
    return Terms(int(p * MICRO), principal, cap, sol, fee, rent, basis, exit_fee,
                 network, stop, cushion)


@dataclass(frozen=True, slots=True)
class Quote:
    principal_raw: int                 # exact USDC input
    buy_min_raw: int                   # minimum token output
    reverse_in_raw: int                # token input to the observed reverse quote
    reverse_min_raw: int               # minimum USDC output
    decimals: int                      # token decimals
    mark_usd: D                        # USD per whole token at screening
    spot_usd: D | None = None          # if absent, assume unchanged mark
    buy_out_raw: int | None = None     # optional before-slippage output
    reverse_out_raw: int | None = None


def _route(minimum, quoted, value, reference):
    """Value of minimum and of reference are both measured in USD."""
    if value < reference * D(".97") or value > reference * D("1.03"):
        return False
    if quoted is None:
        return True
    _raw(quoted, "route_output")
    return ((quoted * 9925 + 9999) // 10000 == minimum
            and quoted * value <= minimum * reference * D("1.03"))


@_precise
def check(terms: Terms, q: Quote) -> tuple[str, ...]:
    """Return all applicable financial objections. Empty means only these tests pass.

    Missing or malformed raw fields raise Rejected. Incompatible quote sizes
    stop evaluation before comparing proceeds or using token amounts.
    """
    _require(type(terms) is Terms and type(q) is Quote, "missing_terms_or_quote")
    for name in ("principal_raw", "buy_min_raw", "reverse_in_raw", "reverse_min_raw"):
        _raw(getattr(q, name), name)
    _raw(q.decimals, "decimals", 0, 18)
    mark = _number(q.mark_usd, "mark")
    spot = mark if q.spot_usd is None else _number(q.spot_usd, "spot")
    reasons = []
    if q.principal_raw != terms.principal_raw:
        reasons.append("principal_mismatch")
    if q.reverse_in_raw != q.buy_min_raw:
        reasons.append("reverse_input_mismatch")
    if reasons:
        return tuple(reasons)
    principal = D(terms.principal_raw) / MICRO
    qty = D(q.buy_min_raw) / 10 ** q.decimals
    returned = D(q.reverse_min_raw) / MICRO
    if not mark * D(".97") <= spot <= mark * D("1.03"):
        reasons.append("mark_drift")
    if not _route(q.buy_min_raw, q.buy_out_raw, qty * spot, principal):
        reasons.append("buy_price_band")
    if not _route(q.reverse_min_raw, q.reverse_out_raw, returned, qty * spot):
        reasons.append("reverse_price_band")
    if q.reverse_min_raw < terms.network_floor_raw:
        reasons.append("network_95")
    net = min(qty * mark, principal * D(".97"), returned) - terms.exit_fee_usd
    if net <= terms.basis_usd * STOP:
        reasons.append("hard_stop_15")
    return tuple(reasons)


@dataclass(frozen=True, slots=True)
class Lot:
    mint: str
    original: int
    raw: int
    decimals: int
    basis_usd: D
    token_rent: int
    mark_usd: D
    high_usd: D
    marked_at: D
    tier: int = 0
    last_sale_at: D | None = None

    @property
    @_precise
    def value_usd(self):
        return self.mark_usd * self.raw / 10 ** self.decimals

    @property
    @_precise
    def signal(self):
        # Cross-multiply to avoid rounding a fractional remaining basis.
        value = self.value_usd * self.original
        basis = self.basis_usd * self.raw
        if value <= basis * STOP:
            return HARD
        if self.tier and self.mark_usd <= self.high_usd * D(".90"):
            return TRAIL
        if self.tier == 0 and value >= basis * MULTIPLES[TP1]:
            return TP1
        if self.tier == 1 and value >= basis * MULTIPLES[TP2]:
            return TP2
        return None

    @property
    def exit_raw(self):
        if not self.signal:
            return 0
        return self.raw if self.signal in (HARD, TRAIL) else max(1, self.raw // 2)


@dataclass(frozen=True, slots=True)
class Book:
    """Immutable scenario. Each successful event returns a new Book.

    Opening free balances may represent a mid-study checkpoint. The original
    $0.42/$0.82 limits stay fixed. Existing empty accounts are never booked as
    new assets. Keep one instance per mutually exclusive scenario.
    """
    usdc_raw: int
    lamports: int
    sol_usd: D
    has_wsol: bool = False
    token_accounts: frozenset[str] = frozenset()
    lots: tuple[Lot, ...] = ()
    cooldowns: tuple[tuple[str, D], ...] = ()
    at: D = D(0)
    fees_lamports: int = 0
    tied_lamports: int = 0
    recovered_lamports: int = 0
    realized_usd: D = D(0)

    def __post_init__(self):
        _raw(self.usdc_raw, "cash", 0)
        _raw(self.lamports, "native", 0)
        _flags(self.has_wsol)
        _require(type(self.token_accounts) is frozenset, "account_set")
        object.__setattr__(self, "sol_usd", _number(self.sol_usd, "sol_price", D(".01"), D("100000")))

    @property
    @_precise
    def cash_equity_usd(self):
        """Cash plus remaining native SOL, including reserved gas. No open lot marks."""
        return D(self.usdc_raw) / MICRO + self.lamports * self.sol_usd / LAMPORTS

    @property
    @_precise
    def equity_usd(self):
        """Staged marked equity, not guaranteed liquidation proceeds."""
        return self.cash_equity_usd + sum(x.value_usd for x in self.lots)

    def lot(self, mint):
        found = next((x for x in self.lots if x.mint == mint), None)
        _require(found is not None, "unknown_lot")
        return found

    def _time(self, now):
        return _number(now, "time_order", self.at)

    @_precise
    def size(self, mint, plan, now, *, token_2022=True, uses_wsol=True, fee=FEE_CAP):
        t = self._time(now)
        _flags(uses_wsol)
        _require(type(mint) is str and mint.strip(), "mint")
        _require(len(self.lots) < MAX_OPEN, "positions")
        _require(all(x.mint != mint for x in self.lots), "already_held")
        _require(t >= dict(self.cooldowns).get(mint, 0), "cooldown")
        _require(all(t - x.marked_at <= FRESH for x in self.lots), "stale_mark")
        _require(not any(x.signal for x in self.lots), "pending_exit")
        terms = size(plan, self.sol_usd, self.equity_usd, token_2022=token_2022,
                     new_token=mint not in self.token_accounts,
                     new_wsol=uses_wsol and not self.has_wsol, fee=fee)
        _require(terms.plan_raw <= self.usdc_raw, "cash")
        _require(D(terms.plan_raw) / MICRO <= terms.cap_usd, "plan_equity_cap")
        reserve = GAS_RESERVE + 3 * FEE_CAP * (len(self.lots) + 1)
        _require(self.lamports - fee - terms.deposit_lamports >= reserve, "native_reserve")
        return terms

    @_precise
    def buy(self, mint, plan, quote, now, *, token_2022=True, uses_wsol=True, fee=FEE_CAP):
        terms = self.size(mint, plan, now, token_2022=token_2022, uses_wsol=uses_wsol, fee=fee)
        reasons = check(terms, quote)
        _require(not reasons, ",".join(reasons))
        t = self._time(now)
        raw = quote.buy_min_raw
        price = D(terms.principal_raw) * 10 ** quote.decimals / (MICRO * raw)
        rent = 0 if mint in self.token_accounts else (EXTENSION_DEPOSIT if token_2022 else SPL_DEPOSIT)
        x = Lot(mint, raw, raw, quote.decimals, terms.basis_usd, rent, price, price, t)
        return replace(self, usdc_raw=self.usdc_raw - terms.principal_raw,
                       lamports=self.lamports - fee - terms.deposit_lamports,
                       at=t, lots=self.lots + (x,), has_wsol=self.has_wsol or uses_wsol,
                       token_accounts=self.token_accounts | {mint},
                       fees_lamports=self.fees_lamports + fee,
                       tied_lamports=self.tied_lamports + terms.deposit_lamports)

    def mark(self, mint, mark_usd, now):
        """Supply a new mark before a trigger sale. This event never books proceeds."""
        old, t = self.lot(mint), self._time(now)
        _require(t > old.marked_at and (old.last_sale_at is None or t > old.last_sale_at),
                 "new_mark_required")
        price = _number(mark_usd, "mark")
        new = replace(old, mark_usd=price, high_usd=max(price, old.high_usd), marked_at=t)
        return replace(self, at=t, lots=tuple(new if x is old else x for x in self.lots))

    @_precise
    def sell(self, mint, in_raw, minimum_raw, now, *, fee=FEE_CAP, out_raw=None,
             horizon=False, recover_token=False, uses_wsol=True):
        """Conditional minimum proceeds for exactly the held or triggered units.

        Horizon sales are an explicit research counterfactual. Recovery is an
        independent sensitivity for a newly paid token deposit on full sale.
        Neither option should be inferred from a mark or from a missing quote.
        """
        _flags(horizon, recover_token, uses_wsol)
        _raw(fee, "fee", high=FEE_CAP)
        _raw(in_raw, "sale_input")
        _raw(minimum_raw, "sale_minimum")
        old, t = self.lot(mint), self._time(now)
        _require(t - old.marked_at <= FRESH, "stale_mark")
        action = old.signal
        _require(horizon or action is not None, "no_signal")
        _require(horizon or old.last_sale_at is None or old.marked_at > old.last_sale_at,
                 "new_mark_required")
        _require(in_raw == (old.raw if horizon else old.exit_raw), "sale_input_mismatch")
        reference = in_raw * old.mark_usd / 10 ** old.decimals
        proceeds = D(minimum_raw) / MICRO
        _require(_route(minimum_raw, out_raw, proceeds, reference), "sale_price_band")
        remain = old.raw - in_raw
        bridge = SPL_DEPOSIT if uses_wsol and not self.has_wsol else 0
        if recover_token:
            _require(not remain and old.token_rent > 0 and not bridge, "unearned_refund")
        refund = old.token_rent if recover_token else 0
        net = proceeds - (fee + bridge) * self.sol_usd / LAMPORTS
        if not horizon and action in MULTIPLES:
            _require(net * old.original >= old.basis_usd * in_raw * MULTIPLES[action],
                     "profit_net")
        rest = tuple(x for x in self.lots if x is not old)
        if remain:
            rest += (replace(old, raw=remain, tier=old.tier + 1, last_sale_at=t),)
        # Never fund a sale with an assumed refund. Discretionary sales leave
        # enough capacity for the remaining tiers and final protective sale.
        slots = 0 if not horizon and action in (HARD, TRAIL) else sum(
            min(x.raw, 3 - x.tier) for x in rest)
        _require(self.lamports - fee - bridge >= GAS_RESERVE + slots * FEE_CAP, "native_reserve")
        cooldowns = {m: until for m, until in self.cooldowns if until > t}
        if not remain:
            cooldowns[mint] = t + COOLDOWN
        pnl = (net + refund * self.sol_usd / LAMPORTS
               - old.basis_usd * in_raw / old.original)
        return replace(self, usdc_raw=self.usdc_raw + minimum_raw,
                       lamports=self.lamports - fee - bridge + refund,
                       at=t, lots=rest, cooldowns=tuple(cooldowns.items()),
                       has_wsol=self.has_wsol or uses_wsol,
                       token_accounts=self.token_accounts - {mint} if refund else self.token_accounts,
                       fees_lamports=self.fees_lamports + fee,
                       tied_lamports=self.tied_lamports + bridge - refund,
                       recovered_lamports=self.recovered_lamports + refund,
                       realized_usd=self.realized_usd + pnl)

    @_precise
    def failed_fee(self, now, *, fee=FEE_CAP):
        """Optional finalized transaction failure. A rejected quote costs zero."""
        _raw(fee, "fee", high=FEE_CAP)
        _require(self.lamports >= fee, "native")
        return replace(self, at=self._time(now), lamports=self.lamports - fee,
                       fees_lamports=self.fees_lamports + fee,
                       realized_usd=self.realized_usd - fee * self.sol_usd / LAMPORTS)
