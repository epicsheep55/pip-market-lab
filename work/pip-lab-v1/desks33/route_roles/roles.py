"""Pure, explanatory conditions. No execution authority, votes or I/O."""
from decimal import Decimal, localcontext
import re
from typing import NamedTuple


class Scope(NamedTuple):
    position: int
    slot: int
    coin: int
    pool: int
    amount: int
    bps: int


class Prior(NamedTuple):
    approved: bool | None
    yes: int | None
    faults: int | None
    rug: bool | None
    macro: bool | None
    sniper: bool | None
    exit: bool | None
    chart: bool | None
    full_fresh: bool | None
    source_age_checked: bool | None


class Leg(NamedTuple):
    scope: Scope
    request_raw: int | None
    input_raw: int | None
    nominal_raw: int | None
    minimum_raw: int | None
    requested_bps: int | None
    reported_bps: int | None
    impact_pct: str | None
    validated: bool | None
    send: tuple | None
    done: tuple | None


class Risk(NamedTuple):
    btc: str | None
    sol: str | None
    volatility: str | None
    macro_fresh: bool | None
    migration: bool | None
    issuer_clear: bool | None
    no_adverse: bool | None
    portfolio_clear: bool | None
    capacity: bool | None


class Snapshot(NamedTuple):
    baseline: Prior | None
    scope: Scope | None
    entry: Leg | None
    sale: Leg | None
    risk: Risk | None
    screen: tuple | None
    begin: tuple | None
    review: tuple | None
    published: tuple | None
    rate: str | None
    fees_micro: tuple | None


def intersect(baseline, coverage, unwind, risk):
    states = baseline, coverage, unwind, risk
    if any(type(s) is not str or s not in ("supported", "held", "unknown") for s in states):
        raise ValueError('invalid evidence state')
    if "held" in states:
        return "held"
    return "unknown" if "unknown" in states else "supported"


class _Notes:
    def __init__(self):
        self.holds = []
        self.gaps = []

    def take(self, valid, name):
        if valid is None:
            self.gaps.append(name)
        elif valid is not True:
            self.holds.append(name)

    def output(self):
        state = "held" if self.holds else "unknown" if self.gaps else "supported"
        return dict(state=state, reasons=self.holds + self.gaps, refused=self.holds, missing=self.gaps)


def _integer(value, lo=1, hi=2**64-1):
    return type(value) is int and lo <= value <= hi


def _decimal(value):
    if type(value) is not str or not re.fullmatch(r"-?(?:0|[1-9][0-9]{0,6})(?:\.[0-9]{1,32})?", value):
        return None
    return Decimal(value)


def _scope(obj):
    return (type(obj) is Scope and _integer(obj.position, 1, 12) and _integer(obj.slot, 1, 3)
            and _integer(obj.coin) and _integer(obj.pool)
            and _integer(obj.amount, 600000, 600000) and _integer(obj.bps, 74, 74))


def _prior(obj):
    out = _Notes()
    if type(obj) is not Prior:
        out.take(None if obj is None else False, 'original decision')
        return out.output()
    for field in ("approved", "rug", "macro", "sniper", "exit", "chart", "full_fresh", "source_age_checked"):
        out.take(getattr(obj, field), 'prior ' + field)
    out.take(None if obj.yes is None else _integer(obj.yes,10,12), 'ten valid YES')
    out.take(None if obj.faults is None else _integer(obj.faults,0,0), 'no faults')
    return out.output()


def _clocks(out, x, both):
    if type(x.entry) is not Leg or (both and type(x.sale) is not Leg):
        out.take(None, 'paired timing' if both else 'entry timing')
        return
    points = [x.screen, x.begin, x.entry.send, x.entry.done]
    if both:
        points += [x.sale.send, x.sale.done]
    points += [x.review, x.published]
    if any(t is None for t in points):
        out.take(None, 'timestamp')
        return
    if not all(type(t) is tuple and len(t)==2 and all(_integer(u) for u in t) for t in points):
        out.take(False,'clock format')
        return
    failures = set()
    for clock in zip(*points):
        start, stage, sent, _, *tail = clock
        end = tail[-1]
        if any(a > b for a,b in zip(clock,clock[1:])):
            failures.add('reversed or future clock')
        if end-start >= 30_000_000_000 or end-stage >= 20_000_000_000:
            failures.add('batch expired')
        # The lab study uses an at-most-12-second pair window. Origin age
        # is a different field and remains separately required in the prior.
        if end-sent > 12_000_000_000:
            failures.add('pair expired')
        if both and tail[0]-sent < 2_125_000_000:
            failures.add('request spacing')
    for failure in sorted(failures):
        out.take(False, failure)


def _side(out, scope, leg, amount, label):
    if type(leg) is not Leg:
        out.take(None if leg is None else False, label + ' absent or malformed')
        return False
    if scope is None or leg.scope is None:
        out.take(None, label+' identity')
    else:
        out.take(_scope(scope) and _scope(leg.scope) and leg.scope == scope, label+' identity')
    out.take(leg.validated,label+' original validation')
    out.take(None if amount is None or leg.request_raw is None or leg.input_raw is None
             else _integer(amount) and _integer(leg.request_raw) and _integer(leg.input_raw)
             and amount == leg.request_raw == leg.input_raw, label+' exact input')
    out.take(None if leg.requested_bps is None or leg.reported_bps is None else
             _integer(leg.requested_bps,74,74) and _integer(leg.reported_bps,74,74), label+' slippage')
    n, m, b = leg.nominal_raw, leg.minimum_raw, leg.reported_bps
    if n is None or m is None or b is None:
        out.take(None, label+' guaranteed minimum')
    else:
        out.take(_integer(n) and _integer(m) and _integer(b,0,74) and m<=n
                 and abs(m*10000 - n*(10000-b)) < 10000 and m*10000 >= n*9925,
                 label+' guaranteed minimum')
    impact = _decimal(leg.impact_pct)
    out.take(None if leg.impact_pct is None else
             impact is not None and Decimal(-1) <= impact <= Decimal(1), label+' absolute impact')
    return True


def _coverage(x):
    # Original entry evidence alone. A chart, sale, authorization and current
    # origin freshness remain separate, mandatory for any intersection.
    result = _Notes()
    _side(result, x.scope, x.entry, 600000, 'entry')
    _clocks(result, x, False)
    return result.output()


def _unwind(x):
    out = _Notes()
    # No reverse means no observation of exit feasibility. Preserve a rejected
    # entry in coverage and the prior instead of double-counting it as an exit.
    if x.sale is None:
        out.take(None, 'sale unobserved')
        return out.output()
    if type(x.entry) is Leg:
        amount = x.entry.minimum_raw
        out.take(None if x.entry.scope is None or x.scope is None else
                 _scope(x.entry.scope) and _scope(x.scope) and x.entry.scope == x.scope,
                 'entry lot provenance')
        out.take(x.entry.validated,'accepted entry minimum')
    else:
        amount = None
        out.take(None if x.entry is None else False, 'entry lot provenance')
    if not _side(out, x.scope, x.sale, amount, 'sale'):
        return out.output()
    _clocks(out, x, True)
    rate, fees = _decimal(x.rate), x.fees_micro
    rate_ok = rate is not None and Decimal('.995') <= rate <= Decimal('1.005')
    fee_ok = type(fees) is tuple and len(fees)==2 and all(_integer(f,0,100000) for f in fees)
    out.take(None if x.rate is None else rate_ok,'USD conversion')
    out.take(None if fees is None else fee_ok,'known extra costs for both sides')
    if _integer(x.sale.minimum_raw) and _scope(x.scope):
        if x.sale.minimum_raw*100 < x.scope.amount*95:
            out.take(False,'below 95% even before costs at par')
        elif rate_ok and fee_ok:
            with localcontext() as ctx:
                ctx.prec=96
                debit = Decimal(x.scope.amount) * max(1,rate)
                net = Decimal(x.sale.minimum_raw) * min(1,rate) - sum(fees)
                out.take(net * 100 >= debit * 95,'net proceeds below 95%')
    return out.output()


def _risk(v):
    out = _Notes()
    if type(v) is not Risk:
        out.take(None if v is None else False,'independent risk record')
        return out.output()
    for k in ('macro_fresh','migration','issuer_clear','no_adverse','portfolio_clear','capacity'):
        out.take(getattr(v,k),k)
    for k, valid in [('btc', lambda d:-6<d<=1000), ('sol',lambda d:-10<d<=1000),
                     ('volatility',lambda d:0<=d<20)]:
        raw = getattr(v,k)
        value = _decimal(raw)
        out.take(None if raw is None else value is not None and valid(value), k)
    return out.output()


def assess(snapshot):
    if type(snapshot) is not Snapshot:
        raise ValueError('immutable Snapshot required')
    prior = _prior(snapshot.baseline)
    coverage = _coverage(snapshot)
    unwind = _unwind(snapshot)
    risk = _risk(snapshot.risk)
    final = intersect(prior['state'], coverage['state'], unwind['state'], risk['state'])
    return dict(baseline=prior['state'], baseline_details=prior,
                coverage=coverage, unwind=unwind, risk=risk, intersection=final,
                approval=False, live_authority=False, research_only=True)
