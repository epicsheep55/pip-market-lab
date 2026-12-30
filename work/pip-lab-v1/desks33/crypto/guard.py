"""Inert rehearsal for explaining a refusal. Cannot produce a positive quote or ballot."""
from typing import NamedTuple


class Scope(NamedTuple):
    position: int
    slot: int
    mint: str
    pool: str
    entry: int
    bps: int


class Check(NamedTuple):
    expected: Scope
    observed: Scope
    candidate: object
    plan: object
    reverse_input: int | None
    sent: tuple[int, int]
    received: tuple[int, int]
    review: tuple[int, int]
    cycle_start: tuple[int, int]
    pricing_start: tuple[int, int]


def raw(value):
    return type(value) is int and 0 < value < 2**64


def valid_scope(scope):
    return (type(scope) is Scope and type(scope.position) is int and 1 <= scope.position <= 12
            and type(scope.slot) is int and 1 <= scope.slot <= 3
            and type(scope.pool) is str and bool(scope.pool)
            and type(scope.mint) is str and bool(scope.mint)
            and raw(scope.entry) and scope.entry == 600000
            and type(scope.bps) is int and scope.bps == 74)


def blocker(check, env):
    s, t, c, p = check.expected, check.observed, check.candidate, check.plan
    if not valid_scope(s) or not valid_scope(t) or s != t:
        return 'wrong request, market or slot'
    if (type(c) is not env['Candidate'] or type(p) is not env['Plan']
            or (c.mint,c.pair) != (s.mint,s.pool)
            or not raw(c.entry_quote_raw) or c.entry_quote_raw != s.entry):
        return 'unbound candidate, pool or entry'
    if (not raw(check.reverse_input) or not raw(c.tokens_quote_raw)
            or check.reverse_input != c.tokens_quote_raw):
        return 'missing or mismatched reverse input'
    stamps = (check.cycle_start, check.pricing_start, check.sent, check.received, check.review)
    for point in stamps:
        if type(point) is not tuple or len(point)!=2 or not all(raw(x) for x in point):
            return 'missing or malformed clock'
    for cycle, pricing, sent, done, review in zip(*stamps):
        if not cycle <= pricing <= sent <= done <= review:
            return 'clock reversed'
        if review-cycle >= 30_000_000_000 or review-pricing >= 20_000_000_000:
            return 'batch expired'
        if review-sent > 12_000_000_000:
            return 'pair expired'
    now = check.review[0] / 1_000_000_000
    return env['route_risk'](c, p, now)


def diagnostics(first, second, env):
    """Same-object, same-call, negative-only reuse. Nothing is retained on return."""
    issue = blocker(first, env)
    reuse_negative = bool(issue) and second is first
    other = issue if reuse_negative else blocker(second, env)
    return dict(messages=[value or 'incomplete evidence for approval' for value in (issue, other)],
                evaluations=1 if reuse_negative else 2, approval=False, observed_credit=0)
