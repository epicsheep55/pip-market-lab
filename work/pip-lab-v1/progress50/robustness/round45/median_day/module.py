"""Rank fixed ZEC entry days using one signed vote per full account."""
from collections import defaultdict
from datetime import datetime
from decimal import Decimal as D, localcontext
from itertools import product


RULES = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43")
PANELS = tuple(product(("kucoin", "binance"), ("0", "200")))


def _daily(rows):
    totals = defaultdict(D)
    for row in rows:
        if row["symbol"] != "ZEC":
            continue
        stamp = row["entry"]
        entry = datetime.fromisoformat(stamp)
        if entry.strftime("%Y-%m-%dT%H:00Z") != stamp or not row["exit"]:
            raise ValueError("invalid entry or missing exit")
        net = D(row["credit"]) - D(row["debit"])
        if not net.is_finite() or D(row["net"]) != net:
            raise ValueError("inconsistent ZEC net")
        totals[stamp[:10]] += net
    return dict(totals)


def _rank(votes):
    scores = []
    for day, amounts in votes.items():
        if len(amounts) != 9:
            raise ValueError("requires nine account contributions per day")
        breadth = sum(v > 0 for v in amounts)
        if breadth:
            scores.append((day, sorted(amounts)[4], breadth))
    eligible = [r for r in scores if r[1] > 0 and r[2] >= 2]
    eligible.sort(key=lambda r: (-r[1], -r[2], r[0]))
    widest = min(scores, key=lambda r: (-r[2], -r[1], r[0]), default=None)
    ranking = [dict(date=day, median=format(value, "f"), breadth=n) for day, value, n in eligible]
    return dict(date=ranking[0]["date"] if ranking else "",
                median=ranking[0]["median"] if ranking else "",
                winning_rules=ranking[0]["breadth"] if ranking else 0,
                broadest=widest[0] if widest else "",
                broadest_median=format(widest[1], "f") if widest else "",
                broadest_winning_rules=widest[2] if widest else 0, ranking=ranking)


def analyze(cases):
    with localcontext() as context:
        context.prec = 64
        required = {(r, "full", *p) for r in RULES for p in PANELS}
        if {key for key in cases if key[1] == "full"} != required:
            raise ValueError("incomplete or unexpected full account panel")
        totals = {(r, p): _daily(cases[r, "full", *p]) for r in RULES for p in PANELS}
        days = sorted({d for ledger in totals.values() for d in ledger})
        panels = {p: {d: tuple(totals[r, p].get(d, D(0)) for r in RULES)
                      for d in days} for p in PANELS}
        common = {d: tuple(min(panels[p][d][i] for p in PANELS) for i in range(len(RULES)))
                  for d in days}
        result = {"|".join(p): _rank(panels[p]) for p in PANELS}
        result["global"] = _rank(common)
        return result
