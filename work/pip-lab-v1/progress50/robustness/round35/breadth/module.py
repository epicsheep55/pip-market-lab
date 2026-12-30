"""Fixed intersections of matched-feed daily decisions, with original lots."""
from decimal import Decimal as D, localcontext


HOURS = (1, 4, 12, 24)
FEEDS = ("kucoin", "binance")


def _index(case, rows):
    window, feed, micro = case
    index, decisions = {}, set()
    for row in rows:
        if (row["window"], row["signal"], row["execution"], row["mode"], row["micro"]) != (
                window, feed, feed, "daily", micro):
            raise ValueError("misplaced sale or unmatched feed")
        key = row["decision"], row["symbol"], row["entry"]
        if not all(key) or key[0] in decisions:
            raise ValueError("blank or duplicate purchase")
        decisions.add(key[0])
        debit, units = D(row["debit"]), D(row["units"])
        if not debit.is_finite() or not units.is_finite() or min(debit, units) <= 0:
            raise ValueError("invalid original lot")
        nets = {}
        for h in HOURS:
            mark = row["marks"].get(h)
            if not mark or not mark.get("net"):
                raise ValueError("incomplete horizon")
            net = D(mark["net"])
            if not net.is_finite() or D(mark["credit"]) - debit != net:
                raise ValueError("inconsistent recorded proceeds")
            nets[h] = net
        if nets[24] != D(row["net"]):
            raise ValueError("daily endpoint mismatch")
        index[key] = (units, debit, nets)
    return index


def _groups(keys):
    return {"all": keys, "zec": [k for k in keys if k[1] == "ZEC"],
            "other": [k for k in keys if k[1] != "ZEC"]}


def _summarize(keys, h, feeds):
    n = len(keys)
    result = {"n": n}
    signs = []
    for feed, rows in zip(FEEDS, feeds):
        net = [rows[k][2][h] for k in keys]
        total = sum(net, D(0))
        result[feed + "_net"] = str(total)
        result[feed + "_mean_net"] = str(total / n) if n else None
        result[feed + "_mean_return"] = (
            str(sum(rows[k][2][h] / rows[k][1] for k in keys) / n) if n else None)
        signs.append([(x > 0) - (x < 0) for x in net])
    result["sign_disagreements"] = sum(a != b for a, b in zip(*signs))
    result["opposite_signs"] = sum(a * b == -1 for a, b in zip(*signs))
    return result


def analyze(cases):
    out = {}
    with localcontext() as ctx:
        ctx.prec = 40
        for window, micro in sorted({(w, m) for w, _, m in cases}):
            if {f for w, f, m in cases if (w, m) == (window, micro)} != set(FEEDS):
                raise ValueError("both matched feeds required")
            feeds = [_index((window, f, micro), cases[window, f, micro]) for f in FEEDS]
            a, b = feeds
            common = sorted(a.keys() & b.keys())
            groups = _groups(common)
            excluded = {f: {g: len(v) for g, v in _groups(rows.keys() - set(common)).items()}
                        for f, rows in zip(FEEDS, feeds)}
            out[window + "|" + micro] = dict(
                n=len(common), excluded=excluded,
                different_units=sum(a[k][0] != b[k][0] for k in common),
                marks={str(h): {g: _summarize(keys, h, feeds) for g, keys in groups.items()}
                       for h in HOURS})
    return out
