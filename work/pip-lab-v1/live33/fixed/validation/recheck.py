"""Unapplied data/recheck.py. Only the explicit fixed reference selection carries a guard."""
from dataclasses import replace

INVALID = 'Reference quote evidence changed or expired. Fresh quotes needed'
MISSING = 'Missing full entry and exit quotes'
_PAIR = ('source', 'mint', 'pair', 'quote_pool', 'quote_mint_in_scope', 'quote_full',
         'quote_status', 'quote_at', 'exit_quote_at', 'entry_quote_raw', 'tokens_quote_raw',
         'return_quote_raw', 'impact_pct', 'quote_usdc_price')


def _snapshot(token):
    values = tuple(getattr(token, name, None) for name in _PAIR)
    if any(type(v) not in (bool, int, float, str) for v in values):
        return None
    return tuple((type(v), v) for v in values)


def bind_pair(guard, token):
    """Pin the just-returned leg evidence, before unrelated enrichment can replace a row."""
    original = _snapshot(token)

    def bound(candidate, now, tick_ns):
        return (original is not None and _snapshot(candidate) == original
                and callable(guard) and guard(candidate, now, tick_ns) is True)

    return bound


def recheck(token, plan, guard, now, tick_ns, *, clear_quote, quote_problem):
    """Use the ballot review timestamp and its accompanying monotonic observation.

    None denotes an ordinary route. A selected fixed reference has a callable guard
    bound to its original request, scan and independent public inputs. A failed
    check can only erase quote evidence. It cannot replace, retry or approve a pair.
    """
    if guard is None:
        return token

    def reject(reason):
        # An old positive display string must not survive a cleared pair.
        return replace(clear_quote(token, reason), quote_check='')

    if token.quote_full is not True or token.quote_status != 'verified':
        # Retain original refusal text and remove both legs even on partial data.
        reason = token.quote_status
        if (type(reason) is not str or not reason.strip() or not reason.isprintable()
                or reason.strip() in ('verified', 'Two-way quote checked')):
            reason = MISSING
        return reject(reason)
    try:
        if (type(now) not in (int, float) or not 0 < now < 253402300800
                or type(tick_ns) is not int or not 0 <= tick_ns < 2**64):
            return reject(INVALID)
        issue = quote_problem(token, plan, now)
        if issue:
            return reject(issue)
        if token.source != 'live' or not 0 < token.quote_at <= token.exit_quote_at <= now:
            return reject(INVALID)
        rate = token.quote_usdc_price
        if type(rate) not in (int, float) or not .995 <= rate <= 1.005:
            return reject('Invalid USDC price for this quote')
        if guard(token, now, tick_ns) is True:
            return token
    except Exception:
        # No exception detail or caller-supplied failure reason in the new diagnostic.
        pass
    return reject(INVALID)
