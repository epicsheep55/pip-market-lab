"""Fictional cost check only. No market, timing, route or approval decision."""

_COST = {"buy","sale","principal","entry","exit","rent","refund_assumed","debit","net_recovery"}
_FEES = {"network","priority","setup","other"}
_NUMERIC = {"asset","pool","request","received","units_in","minimum","bps","impact_ppm"}
_LEG = _NUMERIC | {"side","expiry","route"}


def _fields(d, keys):
    return type(d) is dict and d.keys() == keys and all(type(k) is str for k in d)


def _whole(value):
    return type(value) is int and value >= 0


def _matches(leg, copy, side):
    return (_fields(leg, _LEG) and _fields(copy, _LEG)
            and type(leg["side"]) is str and leg["side"] == side
            and type(leg["route"]) is bool
            and (leg["expiry"] is None or _whole(leg["expiry"]))
            and all(_whole(leg[k]) for k in _NUMERIC)
            and all(type(leg[k]) is type(copy[k]) and leg[k] == copy[k] for k in _LEG))


def valid(case):
    """Reconcile a single 50-cent buy and same-lot sale in integer micro-units."""
    if type(case) is not dict or type(case.get("mode")) is not str or case["mode"] != "fictional":
        return False
    pair, costs = case.get("pair"), case.get("costs")
    if type(pair) is not dict or not _fields(costs, _COST):
        return False
    buy, sale = pair.get("buy"), pair.get("sale")
    if not _matches(buy, costs["buy"], "buy") or not _matches(sale, costs["sale"], "sale"):
        return False
    if (buy["asset"] != sale["asset"] or buy["pool"] != sale["pool"]
            or buy["minimum"] != sale["units_in"] or buy["minimum"] == 0 or sale["minimum"] == 0):
        return False
    if not all(_whole(costs[k]) for k in ("principal","rent","refund_assumed","debit","net_recovery")):
        return False
    principal = costs["principal"]
    if principal != buy["units_in"] or principal != 500_000 or costs["refund_assumed"] != 0:
        return False
    for side in ("entry","exit"):
        if not _fields(costs[side], _FEES) or not all(map(_whole, costs[side].values())):
            return False
    entry, exit_fee = sum(costs["entry"].values()), sum(costs["exit"].values())
    debit = principal + entry + costs["rent"]
    recovery = sale["minimum"] - entry - exit_fee
    return (costs["debit"] == debit <= 620_000 and costs["net_recovery"] == recovery
            and 20*recovery >= 19*principal)
