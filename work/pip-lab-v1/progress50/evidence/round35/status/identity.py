"""Link two normalized records. Identity agreement cannot authenticate a quote."""
import re


def _digest(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{64}", value) is not None


def _positive(value):
    return type(value) is int and value > 0


def matched(market, pair):
    """Return strict link equality only. The quote reader checks the actual routes."""
    if type(market) is not dict or type(pair) is not dict:
        return False
    for record in (market, pair):
        if type(record.get("profile")) is not str or record["profile"] != "screen74":
            return False
        if not _digest(record.get("snapshot_ref")):
            return False
        if type(record.get("i")) is not int or record["i"] < 0:
            return False
        if not all(_positive(record.get(k)) for k in ("cycle", "asset", "pool", "at_ms")):
            return False
        if record["asset"] == record["pool"]:
            return False
    if any(market[k] != pair[k] for k in ("snapshot_ref", "cycle", "i", "asset", "pool", "at_ms")):
        return False
    refs = [pair.get(k) for k in ("snapshot_ref", "pair_ref", "buy_ref", "sale_ref")]
    if not all(map(_digest, refs)) or len(set(refs)) != len(refs):
        return False
    amounts = ("principal", "buy_minimum", "sale_input", "sale_minimum", "requested_bps")
    return (all(_positive(pair.get(k)) for k in amounts)
            and pair["principal"] == 500_000
            and pair["requested_bps"] == 74
            and pair["buy_minimum"] == pair["sale_input"])
