"""Retrospective sums by decision date. No reselection, repricing or settlement model."""
from datetime import datetime
from decimal import Decimal


def _cell(window, left, right):
    start_year = {"full": 2025, "restart": 2026}[window]
    monthly = {f"{y}-{m:02}": Decimal(0) for y in range(start_year, 2027)
               for m in range(1, 13) if (start_year, 8) <= (y, m) <= (2026, 11)}
    seen = set()
    total = peak = largest = Decimal(0)
    peak_at, peak_count = "start", 1
    chosen_peak = trough = None
    peak_ties = trough_ties = 0
    common = sorted(left.keys() & right.keys())
    for when in common:
        a, b = left[when], right[when]
        if (when != a["decision"] or when != b["decision"] or not a["symbol"]
                or a["symbol"] != b["symbol"] or a["entry"] != b["entry"]):
            raise ValueError(("mismatched entry", when))
        month = datetime.strptime(when, "%Y-%m-%dT%H:%MZ").strftime("%Y-%m")
        if month not in monthly:
            raise ValueError(("decision outside window", when))
        nets = Decimal(a["net"]), Decimal(b["net"])
        if not all(n.is_finite() for n in nets):
            raise ValueError(("invalid net", when))
        lower = min(nets)
        total += lower
        monthly[month] += lower
        seen.add(month)
        if total >= peak:
            peak_count = peak_count + 1 if total == peak else 1
            peak, peak_at = total, when
        drop = peak - total
        if drop > largest:
            largest, chosen_peak, trough = drop, peak_at, when
            peak_ties, trough_ties = peak_count - 1, 0
        elif drop == largest and drop > 0:
            trough_ties += 1
    worst = min(monthly.values())
    return dict(paired=len(common), net=str(total), drawdown=str(largest),
                peak_decision=chosen_peak, trough_decision=trough,
                peak_ties=peak_ties, trough_ties=trough_ties,
                months=len(monthly), negative_months=sum(v < 0 for v in monthly.values()),
                empty_months=[m for m in monthly if m not in seen],
                worst_months=[m for m, v in monthly.items() if v == worst], worst_net=str(worst),
                monthly={m: str(v) for m, v in monthly.items()})


def analyze(cases):
    return {"|".join(key): _cell(key[0], *ledgers) for key, ledgers in sorted(cases.items())}
