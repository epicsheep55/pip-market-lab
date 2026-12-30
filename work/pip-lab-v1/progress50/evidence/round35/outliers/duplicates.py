"""Check identity and one-use links in an ordered, normalized paper series.

Individual eligibility, freshness and receipt provenance are checked separately.
This function never chooses another row or combines partial attempts.
"""
import re

_HASH = re.compile(r"[0-9a-f]{64}")
_MARKET_LINK = ("snapshot_ref", "i", "cycle", "asset", "pool", "at_ms")


def _positive(value):
    return type(value) is int and value > 0


def _linked(earlier, later, keys):
    return all(type(later.get(k)) is type(earlier[k]) and later[k] == earlier[k] for k in keys)


def unique(blocks):
    """Return whether all attempts have distinct observations and original receipts."""
    if type(blocks) is not list:
        return False
    cycles, observations, used = set(), set(), set()
    previous = 0

    def original(obj, keys):
        for key in keys:
            ref = obj.get(key)
            if type(ref) is not str or not _HASH.fullmatch(ref) or ref in used:
                return False
            used.add(ref)
        return True

    for block in blocks:
        if type(block) is not dict or not {"market", "pair", "cost", "review_ms"} <= block.keys():
            return False
        market, pair, cost = block["market"], block["pair"], block["cost"]
        if type(market) is not dict or not _positive(block["review_ms"]):
            return False
        if not all(_positive(market.get(k)) for k in ("cycle", "asset", "pool", "at_ms")):
            return False
        if type(market.get("i")) is not int or market["i"] < 0:
            return False
        if type(market.get("first")) is not int or market["first"] != market["i"]:
            return False
        when, asset = market["at_ms"], market["asset"]
        cycle_key, time_key = (asset, market["cycle"]), (asset, when)
        if when < previous or cycle_key in cycles or time_key in observations:
            return False
        previous = when
        cycles.add(cycle_key)
        observations.add(time_key)
        if not original(market, ("snapshot_ref",)):
            return False
        if pair is None:
            if cost is not None:
                return False
            continue
        if (type(pair) is not dict or not _positive(pair.get("buy_ms"))
                or not _linked(market, pair, _MARKET_LINK)
                or not original(pair, ("pair_ref", "buy_ref", "sale_ref"))):
            return False
        if cost is not None and (type(cost) is not dict
                or not _linked(pair, cost, ("pair_ref",))
                or not original(cost, ("cost_ref", "review_ref"))):
            return False
    return True
