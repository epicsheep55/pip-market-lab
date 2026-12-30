"""Compare timing on the intersection of the two original daily ledgers."""
from decimal import Decimal as D, localcontext


HOURS = (1, 4, 12, 24)
FEEDS = ("kucoin", "binance")


def _positive(value):
    if value is None or value == "":
        raise ValueError("missing historical value")
    number = D(value)
    if not number.is_finite() or number <= 0:
        raise ValueError("invalid historical value")
    return number


def _index(case, rows):
    window, feed, micro = case
    found, decisions = {}, set()
    for row in rows:
        if (row["window"], row["signal"], row["execution"], row["mode"], row["micro"]) != (
                window, feed, feed, "daily", micro):
            raise ValueError("wrong feed or case")
        key = row["decision"], row["symbol"], row["entry"]
        if not all(key) or key[0] in decisions:
            raise ValueError("blank or duplicate purchase")
        decisions.add(key[0])
        units, c2, c1, o1 = (_positive(row[k]) for k in ("units", "c2", "c1", "o1"))
        prior, delay = c1 - c2, o1 - c1
        gross, returns, beats = {}, {}, {}
        for h in HOURS:
            mark = row["marks"].get(h)
            if not mark or (mark["feed"], mark["micro"], mark["horizon"], mark["decision"],
                            mark["symbol"], mark["entry"]) != (feed, micro, str(h), *key):
                raise ValueError("missing or misplaced holding mark")
            if _positive(mark["units"]) != units:
                raise ValueError("lot changed across holding marks")
            gross[h] = D(mark["gross"])
            if not gross[h].is_finite():
                raise ValueError("invalid gross")
            move = _positive(mark["raw_exit"]) - o1
            returns[h] = move / o1
            beats[h] = delay > 0 and delay * o1 > move * c1
        if gross[24] != D(row["gross"]):
            raise ValueError("daily gross mismatch")
        found[key] = dict(units=units, prior=units*prior, delay=units*delay,
                          prior_return=prior/c2, delay_return=delay/c1,
                          gross=gross, returns=returns, beats=beats)
    return found


def _stats(records):
    def mean_pct(values):
        return str(sum(values, D(0)) * 100 / len(records)) if records else None

    return dict(
        delay=str(sum((r["delay"] for r in records), D(0))),
        prior=str(sum((r["prior"] for r in records), D(0))),
        marks={str(h): str(sum((r["gross"][h] for r in records), D(0))) for h in HOURS},
        delay_pct=mean_pct(r["delay_return"] for r in records),
        prior_pct=mean_pct(r["prior_return"] for r in records),
        marks_pct={str(h): mean_pct(r["returns"][h] for r in records) for h in HOURS},
        positive_delay_beats={str(h): sum(r["beats"][h] for r in records) for h in HOURS},
    )


def analyze(cases):
    out = {}
    with localcontext() as ctx:
        ctx.prec = 40
        for window, micro in sorted({(w, m) for w, _, m in cases}):
            if {f for w, f, m in cases if (w, m) == (window, micro)} != set(FEEDS):
                raise ValueError("both matched feeds required")
            k, b = [_index((window, f, micro), cases[window, f, micro]) for f in FEEDS]
            common = sorted(k.keys() & b.keys())
            groups = dict(all=common, zec=[i for i in common if i[1] == "ZEC"],
                          other=[i for i in common if i[1] != "ZEC"])
            out[window + "|" + micro] = {
                label: dict(n=len(keys), different_units=sum(k[i]["units"] != b[i]["units"] for i in keys),
                            kucoin=_stats([k[i] for i in keys]), binance=_stats([b[i] for i in keys]))
                for label, keys in groups.items()}
    return out
