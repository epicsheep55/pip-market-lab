"""Verify hindsight schedules from eligible daily tickets. No price lookups."""
from datetime import datetime, timedelta
from decimal import Decimal as D, InvalidOperation


START = D(8)
CAP = D("0.62")
LOSS_TO_REDUCED_CAP = START - 10 * CAP
HOUR = timedelta(hours=1)


def _amount(x):
    try:
        y = D(x)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("Missing or invalid amount") from exc
    if not y.is_finite():
        raise ValueError("Nonfinite amount")
    return y


def _stamp(t):
    if not isinstance(t, str) or not t.endswith(":00Z"):
        raise ValueError("Expected UTC hour")
    return datetime.fromisoformat(t)


def _walk(index, decisions, reported, exclude, minimum):
    if not isinstance(decisions, list) or len(decisions) < minimum:
        raise ValueError("Invalid or short path")
    cash = low = START
    net_ex = D(0)
    last = slack = None
    reduced = wins = count_ex = 0
    for d in decisions:
        if d not in index:
            raise ValueError("Unknown decision")
        row = index[d]
        zec = row["symbol"] == "ZEC"
        if not row["symbol"] or (exclude and zec):
            raise ValueError("Unexpected asset")
        when, buy, sell = map(_stamp, (d, row["entry"], row["exit"]))
        if (last is not None and when <= last) or buy != when + HOUR or not buy <= sell <= buy + 24 * HOUR:
            raise ValueError("Overlapping or invalid daily schedule")
        last = sell
        debit, gain = _amount(row["debit"]), _amount(row["net"])
        if not D("0.42") < debit <= CAP:
            raise ValueError("Invalid original debit")
        limit = min(CAP, cash / 10)
        reduced += limit < CAP
        slack = limit - debit if slack is None else min(slack, limit - debit)
        cash += gain
        low = min(low, cash)
        wins += gain > 0
        if not zec:
            net_ex += gain
            count_ex += 1
    net = cash - START
    if net != _amount(reported):
        raise ValueError("Reported path net differs from recorded sum")
    funded = (slack is None or slack >= 0) and low >= 0
    return dict(count=len(decisions), wins=wins, net=str(net), positive=net > 0,
                no_zec_count=count_ex, no_zec_net=str(net_ex), no_zec_positive=net_ex > 0,
                min_cash=str(low), min_headroom=None if slack is None else str(slack),
                reduced_caps=reduced, funded=funded, full_terms_verified=funded and not reduced)


def analyze(eligible, paths):
    """Bounds assume the supplied fixed-lot optima have been verified independently."""
    if set(paths) != {"|".join(k) for k in eligible}:
        raise ValueError("Case keys differ")
    out = {}
    for k, rows in sorted(eligible.items()):
        key, window = "|".join(k), k[0]
        if window not in ("full", "restart"):
            raise ValueError("Unexpected window")
        index = {r["decision"]: r for r in rows}
        if len(index) != len(rows):
            raise ValueError("Duplicate eligible decision")
        out[key] = {}
        for group in ("all", "no_zec"):
            data = paths[key][group]
            exclude = group == "no_zec"
            free = _walk(index, data["path"], data["net"], exclude, 0)
            if _amount(free["net"]) < 0 or free["wins"] != free["count"]:
                raise ValueError("Unrestricted optimum should skip nonpositive sales")
            fixed = None
            if data["net100"] is None:
                if data["path100"] != [] or (window == "full" and free["count"] >= 100):
                    raise ValueError("Inconsistent missing count path")
            else:
                if window != "full":
                    raise ValueError("Restart has no count condition")
                fixed = _walk(index, data["path100"], data["net100"], exclude, 100)
                u, c = _amount(free["net"]), _amount(fixed["net"])
                if c > u or (free["count"] >= 100 and c != u):
                    raise ValueError("Inconsistent unrestricted and count optima")
                # A first reduced cap implies net losses > $1.80 to date.
                # Even with perfect hindsight the remaining suffix cannot beat u.
                bound = u - LOSS_TO_REDUCED_CAP
                fixed.update(reduced_path_ceiling=str(bound),
                             conditional_ceiling=str(max(c, bound)),
                             downsizing_ruled_out=c >= bound,
                             conditional_tight=fixed["full_terms_verified"] and c >= bound)
            out[key][group] = dict(path=free, path100=fixed)
    return out
