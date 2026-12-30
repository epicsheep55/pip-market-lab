"""Unapplied trial02 proposal. No imports, requests, state changes or fallback.

Call after existing gates and the existing funded branches, immediately before
the ordinary reader. The only accepted rate source is the current invocation of
Opportunity's reference_usdc(token, proof, cycle=..., now=..., tick_ns=...).
Use existing preview_market and route_preview.priced as the two callbacks.
"""


def _number(value, low, high):
    return type(value) in (float, int) and low <= value <= high


def preview_rate(book, token, amount, *, mode, watching, disarmed, now, rate, eligible, priced):
    """Return a verified reference rate for one preview, otherwise keep ordinary routing."""
    if (type(mode) is not str or mode != "live" or watching is not True or disarmed is not True
            or type(book) is not dict or type(book.get("mode")) is not str or book["mode"] != mode
            or book.get("reference_only") is not True
            or any(book.get(k) is not False for k in ("connected", "armed", "authorized", "pending"))
            or type(book.get("funded")) is not bool
            or any(type(book.get(k)) is not list or book[k] for k in ("positions", "stale"))
            or not _number(book.get("halt_until"), 0, 0)
            or ("entry_strategy" in book and (type(book["entry_strategy"]) is not str
                                               or book["entry_strategy"] != "flip12-v1"))
            or not _number(amount, .50, 1.) or round(amount, 2) != amount
            or not _number(rate, .995, 1.005) or not _number(now, 1e-9, 253402300799)):
        return None
    # Both funded and the account's conversion can be historical while disconnected.
    # Neither is evidence of a current conversion. Only a new public proof is used.
    try:
        if (token.source != "live" or token.dex_id != "pumpswap"
                or token.contract_safe is not True or token.migration_verified is not True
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
