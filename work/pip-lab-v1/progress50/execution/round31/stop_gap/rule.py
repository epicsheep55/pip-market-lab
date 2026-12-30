"""Five invented market snapshots and the pre-cap allocation choice only."""


def market_cases() -> dict[str, dict]:
    base = dict(btc_change_pct=0, sol_change_pct=0, volatility_pct=5,
                liquidity_usd=100_000, whale_wallets=3)
    return {
        "calm-low": dict(base, liquidity_usd=49_999),
        "calm-middle": dict(base, liquidity_usd=50_000),
        "calm-high": base,
        "adverse-high": dict(base, btc_change_pct=-2.01),
        "unknown-high": dict(base, btc_change_pct=None),
    }


def _number(value, low, high=1e20):
    return type(value) in (int, float) and low <= value <= high


def tier(x: dict) -> tuple[bool, str]:
    """Return the planning calm flag and allocation fraction. This is no ballot."""
    calm = (_number(x.get("btc_change_pct"), -2, 100)
            and _number(x.get("sol_change_pct"), -3, 100)
            and _number(x.get("volatility_pct"), 0, 12))
    if not calm or not _number(x.get("liquidity_usd"), 50_000):
        return calm, "0.05"
    if _number(x.get("liquidity_usd"), 100_000) and _number(x.get("whale_wallets"), 3):
        return True, "0.10"
    return True, "0.075"
