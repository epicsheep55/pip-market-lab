"""Unapplied trial02 proposal. No requests, account mutation or fallback.

Call after existing gates and the existing funded branches, immediately before
the ordinary reader. The only accepted rate source is the current invocation of
Opportunity's reference_usdc(token, proof, cycle=..., now=..., tick_ns=...).
Use existing preview_market and route_preview.priced as the two callbacks.
"""
from fractions import Fraction


def _number(value, low, high):
    return type(value) in (float, int) and low <= value <= high


def disconnected(book, mode, watching):
    """Cheap eligibility for preserving public input clocks. This never selects a request."""
    if (type(mode) is not str or mode != "live" or watching is not True
            or type(book) is not dict or type(book.get("mode")) is not str or book["mode"] != mode
            or type(book.get("execution")) is not str or book["execution"] != "real"
            or book.get("protective_stops_active") is not False or "entry_strategy" in book
            or any(book.get(k) is not False for k in ("connected", "armed", "authorized", "pending"))
            or type(book.get("funded")) is not bool
            or any(type(book.get(k)) is not list or book[k] for k in ("positions", "stale"))
            or not _number(book.get("halt_until"), 0, 0)):
        return False
    return True


def _reference(book, mode, watching, amount):
    return (disconnected(book, mode, watching) and book.get("reference_only") is True
            and _number(amount, .50, 1.) and round(amount, 2) == amount)


def preview_rate(book, token, amount, *, mode, watching, disarmed, now, rate, eligible, priced):
    """Internal preflight only. The public proof must come through reference_options."""
    if (not _reference(book, mode, watching, amount) or disarmed is not True
            or not _number(rate, .995, 1.005) or not _number(now, 1e-9, 253402300799)):
        return None
    # Both funded and the account's conversion can be historical while disconnected.
    # Neither is evidence of a current conversion. Only a new public proof is used.
    try:
        if (token.source != "live" or token.dex_id != "pumpswap"
                or token.contract_safe is not True or token.migration_verified is not True
                or type(token.migration_source) is not str
                or token.migration_source != "Solana finalized · PumpSwap"
                or type(token.mint_decimals) is not int or not 0 <= token.mint_decimals <= 18
                or not _number(token.price, 1e-20, 1e20)):
            return None
        for stamp in (token.observed_at, token.migration_at):
            if not _number(stamp, 1e-9, now) or now - stamp > 90:
                return None
        if eligible(token, now) is True and priced(token, rate) is True:
            return rate
    except Exception:
        # A failed preflight must not change the existing ordinary reader.
        pass
    return None


def reference_options(book, token, amount, *, mode, watching, disarmed, cycle,
                      proof, clock, reference_usdc, eligible, priced, on_selected=None):
    """Build kwargs before selecting the sole reader. None means keep the original reader.

    disarmed() must positively check the current watch scope, same cycle,
    DISARM present and STOP absent. clock() supplies wall time and monotonic ns.
    No callback is invoked for an ineligible session. These dependencies must
    be local and read-only. No request, account query or alternate is allowed.
    """
    if (not _reference(book, mode, watching, amount) or proof is None
            or type(cycle) is not int or not 0 < cycle < 2**53):
        return None

    try:
        stamps = (token.observed_at, token.migration_at)
        if not all(_number(t, 1e-9, 253402300799) for t in stamps):
            return None
        oldest = min(Fraction(str(t)) for t in stamps)
    except Exception:
        return None

    first = last = None

    def sample(reading):
        # Elapsed monotonic time continues spending the original 90-second
        # budget if the wall clock stalls. Never round nanoseconds into an epoch.
        nonlocal first, last
        now, tick = reading
        if (not _number(now, 1e-9, 253402300799)
                or type(tick) is not int or not 0 <= tick < 2**64):
            raise ValueError
        wall = Fraction(str(now))
        if last and (wall < last[0] or tick < last[1]):
            raise ValueError
        if first is None:
            first = wall, tick
        elapsed = max(wall - first[0], Fraction(tick - first[1], 1_000_000_000))
        if first[0] - oldest + elapsed > 90:
            raise ValueError
        # The rate proof already ages the DEX observation from both headers.
        # If a migration predates that observation, age that earlier stamp too.
        # A migration completed later must not be backdated to a header.
        if stamps[1] < stamps[0]:
            for header in (proof.mint_clock, proof.price_clock):
                budget = 90 - (Fraction(str(header.wall)) - oldest)
                if tick < header.tick_ns or tick - header.tick_ns > budget * 1_000_000_000:
                    raise ValueError
        last = wall, tick
        return now, tick

    def in_scope(c):
        return (disarmed() is True and _reference(book, mode, watching, amount)
                and stamps == (c.observed_at, c.migration_at))

    def current_rate(c, reading=None):
        try:
            if not in_scope(c):
                return None
            now, tick = sample(clock() if reading is None else reading)
            value = reference_usdc(c, proof, cycle=cycle, now=now, tick_ns=tick)
            if preview_rate(book, c, amount, mode=mode, watching=watching, disarmed=True,
                            now=now, rate=value, eligible=eligible, priced=priced) is None:
                return None
            if not in_scope(c):
                return None
            # Include time spent inside the local evidence checks themselves.
            end, end_tick = sample(clock())
            if (end, end_tick) != (now, tick):
                final = reference_usdc(c, proof, cycle=cycle, now=end, tick_ns=end_tick)
                if not _number(final, value, value):
                    return None
            return value
        except Exception:
            return None

    selected = current_rate(token)
    if selected is None:
        return None

    def reference_guard(candidate, usdc):
        return (candidate is token and _number(usdc, selected, selected)
                and current_rate(candidate) == selected)

    def review_guard(candidate, now, tick_ns):
        # After social enrichment the reviewed object can be an immutable copy.
        # Rebind it through the original proof, size and price on that same cycle.
        raw = getattr(candidate, "entry_quote_raw", None)
        rate = getattr(candidate, "quote_usdc_price", None)
        return (type(raw) is int and raw == round(amount * 1_000_000)
                and _number(rate, selected, selected)
                and current_rate(candidate, (now, tick_ns)) == selected)

    if on_selected is not None:
        on_selected(review_guard)

    return dict(preview=True, usdc=selected, reference_guard=reference_guard)
