"""Validate only the anonymous evidence and decision fields from PIP-355.

The caller checks identities, amount arithmetic, times and the outer row shape.
Neither a quote nor a research vote is an order or a trade.
"""

MARKET = ("dex", "confirmed", "source", "same_mint", "same_pool", "covered")
BOOLEANS = MARKET + ("migration", "rug", "macro", "veto", "quote", "route_also", "exit_skipped")
REASONS = frozenset(("safety no_sale availability chart deferred impact timeout expired cooldown throttled "
                     "no_quote http extra_asset bridge split wrong_pool unsupported threshold unverified "
                     "malformed invalid inconsistent missing unavailable verified other").split())
FACTORS = {"approved", "macro_missing", "market", "migration", "size", "cost", "no_fee"} | {
    "route_" + reason for reason in REASONS}
LABELS = {
    "quote_reason": REASONS,
    "macro_reason": FACTORS | {"equity", "portfolio"},
    "inferred": FACTORS | {"bound_conversion"},
    "base": {"SOL", "USDC", "other"},
    "impact_kind": {"none", "invalid", "missing", "above", "boundary", "unclear"},
    "band": {"unknown", "le1", "1to2", "2to5", "5to10", "gt10"},
    "side": {"buy", "sale", "unknown"},
}
UNRESOLVED = {"missing", "unavailable", "no_quote", "unverified", "malformed",
              "invalid", "inconsistent", "other", "timeout", "http", "expired",
              "deferred", "throttled", "cooldown", "availability"}
UNRESOLVED_FACTORS = {"macro_missing", "no_fee", "bound_conversion"} | {
    "route_" + reason for reason in UNRESOLVED}


def validate(row):
    """Raise ValueError for noncanonical flags, vocabulary or contradictory evidence."""
    if type(row) is not dict or any(type(row.get(key)) is not bool for key in BOOLEANS):
        raise ValueError("missing or ambiguous evidence flags")
    for key, allowed in LABELS.items():
        if type(row.get(key)) is not str or row[key] not in allowed:
            raise ValueError("invalid " + key)
    if row["veto"] != (not (row["rug"] and row["macro"])):
        raise ValueError("veto disagrees with the two risk votes")
    if row["macro"] != (row["macro_reason"] == "approved"):
        raise ValueError("macro vote and recorded reason disagree")
    band, impact = row["band"], row["impact_kind"]
    if ((band in {"1to2", "2to5", "5to10", "gt10"}) != (impact == "above")
            or (band == "le1") != (impact == "boundary")):
        raise ValueError("impact flag disagrees with the recorded band")
    if row["quote"] and not (
        row["dex"] and row["base"] in {"SOL", "USDC"} and row["quote_reason"] == "verified"
        and impact == "none" and row["side"] == "unknown"
        and not row["route_also"] and not row["exit_skipped"]
        and "route_impact" not in (row["macro_reason"], row["inferred"])
    ):
        raise ValueError("usable quote contradicts the original evidence")


def flags(row, age):
    """Group only when verified and not unknown. Keep all other rows separate.

    Age is supplied by the clock check. A known stale review fails freshness.
    Never merge an unknown or unverified row. A missing source, unresolved
    route/reason, unmatched interpretation or incomplete impact report stays
    separate. Provider failures in any reason field are unknown even when
    the market is verified. A safety veto with matching route_safety reasons is known.
    A usable quote may have matching cost reasons and a veto, or matching
    approved reasons and both risk votes. A missing side and band
    are expected when no impact was recorded, including a later impact veto
    documented by the recorded and inferred reasons. No sale side is inferred.
    """
    validate(row)
    if type(age) is not str or age not in ("fresh", "stale", "unknown"):
        raise ValueError("invalid age category")
    evidence = all(row[k] for k in MARKET)
    verified = age == "fresh" and evidence
    approved = verified and row["migration"] and row["rug"] and row["macro"] and not row["veto"]
    reason, recorded, inferred = row["quote_reason"], row["macro_reason"], row["inferred"]
    impact = row["impact_kind"]
    unknown = (
        age == "unknown" or not evidence or row["base"] == "other"
        or reason in UNRESOLVED or recorded != inferred
        or recorded in UNRESOLVED_FACTORS or inferred in UNRESOLVED_FACTORS
        or impact in ("missing", "invalid", "unclear")
        or (impact != "none" and row["side"] == "unknown")
        or (reason == "impact" and impact == "none")
        or (reason == "verified" and not row["quote"] and recorded != "route_impact")
    )
    return dict(verified=verified, approved=approved, usable=row["quote"], unknown=unknown)
