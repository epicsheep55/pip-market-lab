"""Unapplied data/recheck.py. Only the explicit fixed reference selection carries a guard."""

INVALID = 'Reference quote evidence changed or expired. Fresh quotes needed'
MISSING = 'Missing full entry and exit quotes'


def recheck(token, plan, guard, now, tick_ns, *, clear_quote, quote_problem):
    """Use the ballot review timestamp and its accompanying monotonic observation.

    None denotes an ordinary route. A selected fixed reference has a callable guard
    bound to its original request, scan and independent public inputs. A failed
    check can only erase quote evidence. It cannot replace, retry or approve a pair.
    """
    if guard is None:
        return token
    if token.quote_full is not True or token.quote_status != 'verified':
        # Retain original refusal text and remove both legs even on partial data.
        reason = token.quote_status
        if type(reason) is not str or reason in ('', 'verified', 'Two-way quote checked'):
            reason = MISSING
        return clear_quote(token, reason)
    try:
        if (type(now) not in (int, float) or not 0 < now < 253402300800
                or type(tick_ns) is not int or not 0 <= tick_ns < 2**64):
            return clear_quote(token, INVALID)
        issue = quote_problem(token, plan, now)
        if issue:
            return clear_quote(token, issue)
        rate = token.quote_usdc_price
        if type(rate) not in (int, float) or not .995 <= rate <= 1.005:
            return clear_quote(token, 'Invalid USDC price for this quote')
        if guard(token, now, tick_ns) is True:
            return token
    except Exception:
        # No exception detail or caller-supplied failure reason in the new diagnostic.
        pass
    return clear_quote(token, INVALID)
