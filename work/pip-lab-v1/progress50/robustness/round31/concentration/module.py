"""Recorded-dollar decomposition. No schedule generation or repricing."""
from decimal import Decimal as D, localcontext


FIELDS = ("gross", "adverse", "commissions", "fixed", "friction", "net")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def components(row):
    units, buy, sell, debit, credit, gross, net = values = tuple(
        D(row[k]) for k in ("units", "buy", "sell", "debit", "credit", "gross", "net"))
    require(all(x.is_finite() for x in values) and min(units, buy, sell) > 0, "Invalid amounts")
    extra = D(row["micro"]) / 1000000
    principal, proceeds = units * buy, units * sell
    require(debit == principal * D("1.001") + extra and
            credit == proceeds * D("0.999") - extra, "Inconsistent order charges")
    adverse = gross - (proceeds - principal)
    commissions = (principal + proceeds) / 1000
    fixed = 2 * extra
    friction = adverse + commissions + fixed
    require(adverse >= 0 and gross - friction == net == credit - debit, "Net mismatch")
    return dict(zip(FIELDS, (gross, adverse, commissions, fixed, friction, net)))


def analyze(rows, selected, daily, frequency, n):
    require(type(n) is int and n > 0 and rows and daily and selected, "Missing case data")
    require(len(rows) == len(frequency) and all(type(f) is int and 0 <= f <= n for f in frequency)
            and sum(frequency) == n * len(selected), "Invalid occurrence counts")
    require(all(x["decision"] < y["decision"] for x, y in zip(rows, rows[1:])),
            "Eligibility must be ordered and unique")
    charge = rows[0]["micro"]
    require(charge in ("0", "200"), "Unknown fixed charge")
    with localcontext() as context:
        context.prec = 60
        totals = {}
        eligible = {}
        for name, ledger, counts in (("mean", rows, frequency), ("daily", daily, None),
                                     ("observed", selected, None)):
            total = dict.fromkeys(FIELDS, D(0))
            seen = set()
            for i, r in enumerate(ledger):
                d = r["decision"]
                require(d and d not in seen and r["micro"] == charge and r.get("status", "ok") == "ok",
                        "Missing, duplicate or mixed appointment")
                seen.add(d)
                parts = components(r)
                identity = (r["symbol"], r["entry"], r["exit"], r["reason"], D(r["units"]),
                            D(r["buy"]), D(r["sell"]), parts)
                if name == "mean":
                    eligible[d] = identity
                else:
                    require(eligible.get(d) == identity, "Historical trade differs from eligible terms")
                weight = n if counts is None else counts[i]
                for field in FIELDS:
                    total[field] += weight * parts[field]
            totals[name] = total

        def dollars(numerator):
            return format(numerator / n, "f")

        # Reconcile all amounts before division. The numerator preserves repeating means.
        result = {"n": n, "mean_numerators": {k: format(v, "f") for k, v in totals["mean"].items()}}
        for name, values in totals.items():
            result.update({name + "_" + k: dollars(v) for k, v in values.items()})
        require(totals["observed"]["fixed"] == totals["mean"]["fixed"], "Different sale counts")
        for before, after in (("daily", "mean"), ("mean", "observed"), ("daily", "observed")):
            a, b = totals[before], totals[after]
            delta = {"gross_change": b["gross"] - a["gross"],
                     "adverse_saved": a["adverse"] - b["adverse"],
                     "commissions_saved": a["commissions"] - b["commissions"],
                     "fixed_saved": a["fixed"] - b["fixed"]}
            net = b["net"] - a["net"]
            require(sum(delta.values()) == net, "Unreconciled net change")
            delta["net_change"] = net
            result[before + "_to_" + after] = {k: dollars(v) for k, v in delta.items()}
        return result
