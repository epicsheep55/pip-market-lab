"""Fictional linked-quote check. Selection eligibility, time and costs are separate."""

_PAIR = {"scan_i","profile","buy","sale"}
_LEG = {"side","asset","pool","request","received","expiry","units_in","minimum",
        "route","bps","impact_ppm"}


def _units(value):
    return type(value) is int and 0 < value < 2**64


def valid(case):
    """Check the selected market and one exact purchase/minimum-resale pair."""
    if type(case) is not dict or case.get("mode") != "fictional":
        return False
    market, pair = case.get("market"), case.get("pair")
    if type(market) is not dict or type(pair) is not dict or pair.keys() != _PAIR:
        return False
    rows, index = market.get("rows"), market.get("selected")
    if (type(rows) is not list or type(index) is not int or not 0 <= index < len(rows)
            or type(pair["scan_i"]) is not int or pair["scan_i"] != index
            or pair["profile"] != "watch74"):
        return False
    row = rows[index]
    if type(row) is not dict or type(row.get("i")) is not int or row["i"] != index:
        return False
    asset, pool = row.get("asset"), row.get("pool")
    if (type(asset) is not int or type(pool) is not int or min(asset,pool) <= 0 or asset == pool
            or row.get("venue") != "pumpswap" or row.get("same_asset") is not True
            or row.get("same_pool") is not True):
        return False
    expected = 500_000
    for side in ("buy","sale"):
        leg = pair[side]
        if type(leg) is not dict or leg.keys() != _LEG or leg["side"] != side:
            return False
        if (type(leg["asset"]) is not int or leg["asset"] != asset
                or type(leg["pool"]) is not int or leg["pool"] != pool
                or leg["route"] is not True or type(leg["bps"]) is not int or leg["bps"] != 74
                or type(leg["impact_ppm"]) is not int or abs(leg["impact_ppm"]) > 10_000
                or not _units(leg["units_in"]) or leg["units_in"] != expected
                or not _units(leg["minimum"])):
            return False
        expected = leg["minimum"]
    return True
