"""Classify one trial02 public scan quote_status. No I/O, imports, actions or identifiers.

A label describes what the row says. It cannot prove freshness, HTTP dispatch,
budget exhaustion, provider health, wallet eligibility, or a trading decision.
"""

_FIXED = {
    "Quote skipped after a failed safety check": "safety",
    "Quote skipped · no verified recent independent sale": "recency",
    "Quote skipped · account is unavailable or full": "account",
    "Quote deferred · required Sniper chart check failed": "chart",
    "Quote deferred · Smart Money, Dev Check and Volume Flow cannot pass": "deferral",
    "Quote deferred · at least three independent checks cannot pass": "deferral",
    "Quote skipped · route preparation unavailable": "setup",
    "Quote skipped · public reader unavailable": "no_reader",
    "Indicative route unavailable": "reader_error",
    "missing live token or pool": "invalid_input",
    "unsupported venue or quote asset": "invalid_input",
    "invalid screening amount": "invalid_input",
    "invalid USDC precision": "invalid_input",
    "entry public preview unavailable": "entry_setup",
    "entry unverified route preview market": "entry_setup",
    "exit expired round trip": "pair_expired",
    "USDC price changed during voting. Fresh quotes needed": "rate_changed",
    "Missing full entry and exit quotes": "pair_missing",
    "Token or pool differs from the quote": "pair_mismatch",
    "Entry quote expired or missing": "entry_expired_or_missing",
    "Exit quote expired or missing": "exit_expired_or_missing",
    "Entry and exit quotes do not belong to one check": "pair_time",
    "Missing quantity for a full sale": "quantity_missing",
    "Quoted size changed": "size_changed",
    "Unknown price impact": "impact_unknown",
    "Invalid USDC price for this quote": "rate_invalid",
    "Two-way quote checked": "complete",
}

# The reader names a leg even on a local preflight refusal or queue timeout.
_LEG = {
    "on cooldown": "cooldown",
    "rate limited": "rate_limit",
    "no public Jupiter quote (HTTP 400)": "http_400",
    "quote timed out": "timeout",
    "unavailable": "unavailable",
    "invalid endpoint": "setup",
    "requires public market client": "setup",
    "preview missing verified units or USD prices": "preview_inputs",
    "expired market evidence": "market_expired",
    "stale or invalid response": "stale_or_invalid",
    "oversized response": "response",
    "invalid response": "response",
    "malformed quote": "malformed",
    "invalid quote amount": "invalid_amount",
    "missing price impact": "impact_unknown",
    "invalid price impact": "impact_unknown",
    "unexpected transaction or account": "unexpected_fields",
    "no supported Jupiter route": "route_refused",
    "wrong asset or amount": "asset_or_amount",
    "invalid slippage threshold": "slippage",
    "unsupported SOL bridge": "bridge",
    "unsupported intermediate asset": "intermediate",
    "route misses audited pool": "wrong_pool",
    "missing or unsupported route": "route_refused",
    "invalid platform fee": "fee_invalid",
    "unsupported route split": "split_refused",
    "partial or inconsistent route": "route_inconsistent",
    "inconsistent route output": "route_inconsistent",
    "invalid route preview": "preview_invalid",
    "unsupported or inconsistent route preview": "preview_refused",
    "expected a direct USDC route": "direct_required",
    "preview outside the 3% market price limit": "preview_price",
}

# Only local constants are returned. No portion of a label is echoed.
_EXACT = {**_FIXED, **{side + " " + text: side + "_" + kind
                       for side in ("entry", "exit") for text, kind in _LEG.items()}}
_ENTRY = " on entry · exit quote skipped"
_IMPACT = (
    ("Impact ", _ENTRY, "entry_impact"),
    ("Jupiter estimate · Impact ", _ENTRY, "entry_estimate_impact"),
    ("Jupiter estimate · Impact ", " on exit", "exit_estimate_impact"),
    ("entry unsupported SOL bridge · Impact ", "", "entry_bridge_impact"),
    ("exit unsupported SOL bridge · Impact ", "", "exit_bridge_impact"),
    ("entry unsupported intermediate asset · Impact ", "", "entry_bridge_impact"),
    ("exit unsupported intermediate asset · Impact ", "", "exit_bridge_impact"),
    ("entry Impact ", "", "entry_impact"),
    ("exit Impact ", "", "exit_impact"),
)


def _over_cap(text, prefix):
    # The formatter uses two decimals except when that would mask a failure.
    whole, _, frac = text.partition(".")
    if (not 1 <= len(whole) <= 3 or whole.startswith("0") or not frac
            or not text.isascii() or not whole.isdecimal() or not frac.isdecimal()):
        return False
    if prefix in ("entry Impact ", "exit Impact "):
        # Only the exact-decimal guard emits a bare leg-prefixed Impact label.
        return whole == "1" and bool(frac.strip("0")) and float(text) == 1.0
    if len(frac) == 2:
        return 100 < int(whole + frac) <= 10000
    if prefix == "Jupiter estimate · Impact ":
        # Preview multiplies a decimal fraction (36 characters at most) by 100.
        return (whole == "1" and 5 <= len(frac) <= 34 and frac.endswith("00")
                and bool(frac.strip("0")) and frac.ljust(34, "0") <= "005".ljust(34, "0"))
    # The ordinary reader prints a float. Reject padded or rounded-to-one values.
    value = float(text)
    return value > 1 and round(value, 2) == 1 and str(value) == text


def classify(label):
    """Return a fixed short reason for an exact public label, else 'unknown'."""
    if type(label) is not str or not 1 <= len(label) <= 128:
        return "unknown"
    if label in _EXACT:
        return _EXACT[label]
    for prefix, kind in (("entry HTTP ", "entry_http"), ("exit HTTP ", "exit_http")):
        if label.startswith(prefix):
            code = label[len(prefix):]
            # 200 is success. The reader rewrites both 400 and 429.
            if (len(code) == 3 and code.isascii() and code.isdecimal()
                    and "100" <= code <= "599" and code not in ("200", "400", "429")):
                return kind
            return "unknown"
    for prefix, ending, kind in _IMPACT:
        suffix = "% exceeds the 1% cap" + ending
        if label.startswith(prefix) and label.endswith(suffix):
            value = label[len(prefix):-len(suffix)]
            if _over_cap(value, prefix):
                return kind
    return "unknown"
