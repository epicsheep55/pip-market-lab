"""Retrospective decline from each sale's strongest positive interim net."""
from decimal import Decimal


def _summarize(rows):
    names = ("lost", "faded", "improved", "unchanged", "never_positive")
    counts = dict.fromkeys(names, 0)
    final = dict.fromkeys(names, Decimal(0))
    decline = dict.fromkeys(names, Decimal(0))
    peaks = {"1": 0, "4": 0, "12": 0}
    late_gains = 0
    for row in rows:
        net = {h: Decimal(row["marks"][h]["net"]) for h in (1, 4, 12, 24)}
        if not all(x.is_finite() for x in net.values()):
            raise ValueError("non-finite proceeds")
        end = net[24]
        if "net" in row and end != Decimal(row["net"]):
            raise ValueError("terminal net disagrees with recorded sale")
        hour = max((1, 4, 12), key=net.get)  # First maximum wins a tie.
        peak = net[hour]
        if peak <= 0:
            name = "never_positive"
            late_gains += int(end > 0)
        else:
            peaks[str(hour)] += 1
            if end <= 0:
                name = "lost"
            elif end < peak:
                name = "faded"
            elif end > peak:
                name = "improved"
            else:
                name = "unchanged"
            if peak > end:
                decline[name] += peak - end
        counts[name] += 1
        final[name] += end

    groups = {k: dict(n=counts[k], final_net=str(final[k]), giveback=str(decline[k]))
              for k in names}
    return dict(n=sum(counts.values()), strong=sum(peaks.values()), lost=counts["lost"],
                giveback=str(sum(decline.values())), final_net=str(sum(final.values())),
                peak_hours=peaks, late_gains=late_gains, groups=groups)


def analyze(cases):
    out = {}
    for case, rows in sorted(cases.items()):
        if any(not r["symbol"] for r in rows):
            raise ValueError("unidentified symbol")
        out["|".join(case)] = dict(
            all=_summarize(rows),
            zec=_summarize(r for r in rows if r["symbol"] == "ZEC"),
            other=_summarize(r for r in rows if r["symbol"] != "ZEC"),
        )
    return out
