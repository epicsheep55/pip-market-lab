"""Hindsight bounds at fixed terms for every eligible daily nomination."""
from bisect import bisect_right
from decimal import Decimal


def _solve(rows, full):
    # The source uses fixed-width UTC decision and sale-hour strings.
    times = [r["decision"] for r in rows]
    gains = [Decimal(r["net"]) for r in rows]
    following = [bisect_right(times, r["exit"]) for r in rows]
    n = len(rows)
    required = 100 if full else 0
    # best[i][k] maximizes the net of a schedule from i on needing >= k more sales.
    # None means impossible. A zero target may still take additional gains.
    best = [[None] * (required + 1) for _ in range(n + 1)]
    best[n][0] = Decimal(0)
    for i in range(n - 1, -1, -1):
        skip, tail = best[i + 1], best[following[i]]
        for k in range(required + 1):
            remaining = tail[max(k - 1, 0)]
            value = skip[k]
            if remaining is not None:
                take = gains[i] + remaining
                if value is None or take > value:
                    value = take
            best[i][k] = value

    def recover(k):
        result = best[0][k]
        if result is None:
            return None, []
        path = []
        i = 0
        while i < n:
            if best[i][k] == best[i + 1][k]:
                i += 1  # A tie always skips this interval.
            else:
                path.append(times[i])
                i = following[i]
                k = max(k - 1, 0)
        return str(result), path

    net, path = recover(0)
    net100, path100 = recover(100) if full else (None, [])
    return dict(net=net, path=path, net100=net100, path100=path100)


def analyze(eligible):
    output = {}
    for case, candidates in sorted(eligible.items()):
        window, feed, micro = case
        if window not in ("full", "restart"):
            raise ValueError(("unknown window", case))
        rows = sorted(candidates, key=lambda r: r["decision"])
        if len({r["decision"] for r in rows}) != len(rows):
            raise ValueError(("duplicate decision", case))
        for row in rows:
            if (row["decision"] >= row["exit"] or not row["symbol"]
                    or not Decimal(row["net"]).is_finite()):
                raise ValueError(("invalid interval", case, row["decision"]))
        output["|".join(case)] = {
            "all": _solve(rows, window == "full"),
            "no_zec": _solve([r for r in rows if r["symbol"] != "ZEC"], window == "full"),
        }
    return output
