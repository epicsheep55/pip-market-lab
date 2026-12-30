"""Issuer-history scheduling reasons only. A label is never evidence of safety."""
OFF_CURVE = "creator address is off-curve, no direct launch signature possible"
PUMP_SHARING = "Pump fee-sharing address, original launch signer unverified"
# Only for the continuous scanner on the public RPC. These are work bounds,
# never sample sizes. A complete list and all successful details are required.
PUBLIC_SIGNATURES = 12_000
# At six details per 30-second scan a full walk takes at least 16h40m.
# A busy wallet, missing records or contention can exhaust the 24h cache.
PUBLIC_DETAILS = PUBLIC_SIGNATURES
DEEP_SIGNATURE_LIMIT = f"review limit reached at {PUBLIC_SIGNATURES} signatures, earlier history unknown"
DEEP_DETAIL_LIMIT = f"review limit reached at {PUBLIC_DETAILS} successful transactions"
SIGNER_LIMITS = frozenset({
    DEEP_SIGNATURE_LIMIT, DEEP_DETAIL_LIMIT,
    OFF_CURVE, PUMP_SHARING,
    "review limit reached at 999 signatures, earlier history unknown",
    "review limit reached at 600 successful transactions",
})
