"""Adjacent four-month windows, matched by the original settled lots."""
from datetime import datetime
from decimal import Decimal


MONTHS = tuple(f"{year}-{month:02}" for year in (2025, 2026) for month in range(1, 13)
               if (2025, 8) <= (year, month) <= (2026, 11))


def _cell(rows):
    by_month = {m: set() for m in MONTHS}
    net = {}
    for sale in rows:
        month = datetime.strptime(sale["exit"], "%Y-%m-%dT%H:00Z").strftime("%Y-%m")
        lot = (sale["symbol"], sale["entry"], sale["exit"], sale["units"])
        value = Decimal(sale["credit"]) - Decimal(sale["debit"])
        if (month not in by_month or lot in net or not value.is_finite()
                or value != Decimal(sale["net"])):
            raise ValueError("invalid or duplicated settled lot")
        net[lot] = value
        by_month[month].add(lot)

    def total(lots):
        return sum((net[lot] for lot in lots), Decimal(0))

    previous, previous_net, result = set(), Decimal(0), {}
    for i, start in enumerate(MONTHS[:-3]):
        current = set().union(*(by_month[m] for m in MONTHS[i:i + 4]))
        overlap, entering, leaving = previous & current, current - previous, previous - current
        change_in, change_out, current_net = total(entering), total(leaving), total(current)
        if current_net != previous_net + change_in - change_out:
            raise ValueError("adjacent window net mismatch")
        if i and (entering != by_month[MONTHS[i + 3]] or leaving != by_month[MONTHS[i - 1]]):
            raise ValueError("incorrect month transition")
        result[start] = dict(overlap_n=len(overlap), in_n=len(entering), out_n=len(leaving),
                             in_net=format(change_in, "f"), out_net=format(change_out, "f"))
        previous, previous_net = current, current_net
    return result


def analyze(cases):
    return {"|".join(key): _cell(rows) for key, rows in sorted(cases.items())}
