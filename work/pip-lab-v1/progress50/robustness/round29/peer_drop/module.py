"""Deletion bounds on fixed daily sales. No replacement decisions."""
from decimal import Decimal, localcontext


def _bound(values, full):
    ordered = sorted(values, reverse=True)
    winners = sum(x > 0 for x in ordered)
    net = sum(ordered[:winners], Decimal(0))
    # If the quota binds, add zeros first and then the losses closest to zero.
    count = max(100, winners) if full and len(ordered) >= 100 else None
    constrained = sum(ordered[:count], Decimal(0)) if count is not None else None
    status = "not_required" if not full else ("impossible" if count is None else "feasible")
    return str(net), winners, None if constrained is None else str(constrained), count, status


def analyze(recorded):
    output = {}
    with localcontext() as context:
        context.prec = 50
        for (window, feed, micro), rows in recorded.items():
            if window not in ("full", "restart") or feed not in ("kucoin", "binance") or micro not in ("0", "200"):
                raise ValueError("Unexpected account")
            sales, others, seen = [], [], set()
            for row in rows:
                if (row["window"], row["signal"], row["execution"], row["mode"], row["micro"]) != (
                        window, feed, feed, "daily", micro):
                    raise ValueError("Sale does not belong to this matched daily account")
                if not row["symbol"] or not row["decision"] or row["decision"] in seen:
                    raise ValueError("Blank symbol or invalid decision")
                seen.add(row["decision"])
                amount = Decimal(row["net"])
                if not amount.is_finite() or amount != Decimal(row["credit"]) - Decimal(row["debit"]):
                    raise ValueError("Invalid net proceeds")
                sales.append(amount)
                if row["symbol"] != "ZEC":
                    others.append(amount)
            full = window == "full"
            net, positive, net100, kept, status = _bound(sales, full)
            no_zec, positive_ex, no_zec100, kept_ex, status_ex = _bound(others, full)
            output["|".join((window, feed, micro))] = {
                "net": net, "no_zec": no_zec, "net100": net100, "no_zec100": no_zec100,
                "sales": len(sales), "positive": positive, "no_zec_sales": len(others),
                "no_zec_positive": positive_ex, "kept100": kept, "no_zec_kept100": kept_ex,
                "status100": status, "no_zec_status100": status_ex,
                "recorded_net": str(sum(sales, Decimal(0)))}
    return output
