"""Minimum-ticket arithmetic only. Keep each feed and each decision/name separate.

Plan.md retains the 42-cent minimum, the same adjusted price and whole lot,
and the 0.1% commission of runs/brief29/margin/check.py. Only the second
column adds 200 millionths. The gross comparison is not an executable offer.
"""
from decimal import Decimal as D, localcontext


def _index(rows):
    result = {}
    for r in rows:
        key = (r["decision"], r["symbol"])
        if key in result or type(r["nominated"]) is not bool:
            raise ValueError(("duplicate event or invalid nomination", key))
        result[key] = r
    return result


def _costs(a, b):
    if a["nominated"] != b["nominated"] or a["gross"] != b["gross"]:
        raise ValueError("changed nomination or minimum principal")
    gross = a["gross"]
    if gross is None:
        if any(r[k] is not None for r in (a, b) for k in ("minimum", "first_cent")):
            raise ValueError("amount attached to unavailable lot")
        return None
    if any(type(r["gross"]) is not D or not r["gross"].is_finite() for r in (a, b)):
        raise ValueError("inexact principal")
    if gross < D(".42"):
        raise ValueError("below principal requirement")
    base = gross + gross / 1000
    extra = base + D(".0002")
    for row, expected in ((a, base), (b, extra)):
        if type(row["minimum"]) is not D or row["minimum"] != expected:
            raise ValueError("incorrect minimum debit")
        # A cent budget can round up the total only after the exact debit.
        cents = row["first_cent"]
        if type(cents) is not int or not (cents - 1 < 100 * expected <= cents):
            raise ValueError("incorrect first whole cent")
    return gross, base, extra


def compare(base, extra_rows):
    """Partition nominal fits into commission losses, incremental losses and fits."""
    left, right = _index(base), _index(extra_rows)
    if left.keys() != right.keys():
        raise ValueError("unpaired decisions")
    fields = ("rows", "no_lot", "gross_over", "gross_fit", "base_fit", "extra_fit",
              "commission_blocked", "fixed_only_blocked", "combined_blocked")
    caps = {"62": D(".62"), "80": D(".80"), "82": D(".82")}
    output = {scope: {label: dict.fromkeys(fields, 0) for label in caps}
              for scope in ("all", "nominated")}
    with localcontext() as ctx:
        ctx.prec = 60
        for key, a in left.items():
            costs = _costs(a, right[key])
            scopes = ("all", "nominated") if a["nominated"] else ("all",)
            for scope in scopes:
                for label, cap in caps.items():
                    counts = output[scope][label]
                    counts["rows"] += 1
                    if costs is None:
                        counts["no_lot"] += 1
                        continue
                    gross, debit, charged = costs
                    counts["gross_over"] += gross > cap
                    counts["gross_fit"] += gross <= cap
                    counts["base_fit"] += debit <= cap
                    counts["extra_fit"] += charged <= cap
                    counts["commission_blocked"] += gross <= cap < debit
                    counts["fixed_only_blocked"] += debit <= cap < charged
                    counts["combined_blocked"] += gross <= cap < charged
    for scope in output.values():
        for c in scope.values():
            assert c["rows"] == c["no_lot"] + c["gross_over"] + c["gross_fit"]
            assert c["gross_fit"] - c["base_fit"] == c["commission_blocked"]
            assert c["base_fit"] - c["extra_fit"] == c["fixed_only_blocked"]
            assert c["combined_blocked"] == c["commission_blocked"] + c["fixed_only_blocked"]
    return output


def tests():
    def row(i, gross, fixed):
        minimum = None if gross is None else gross * D("1.001") + fixed
        cents = None if minimum is None else int((100 * minimum).to_integral_value(rounding="ROUND_CEILING"))
        return dict(decision=i // 2, symbol="XY"[i % 2], nominated=i in (1, 3),
                    gross=gross, minimum=minimum, first_cent=cents)

    checked = 0
    for label, displaced in (("62", ".6193"), ("80", ".7991"), ("82", ".8191")):
        cap = D(label) / 100
        amounts = (cap, D(displaced), cap - D(".002"), cap + D(".00001"), None)
        a = [row(i, v, D(0)) for i, v in enumerate(amounts)]
        b = [row(i, v, D(".0002")) for i, v in enumerate(amounts)]
        report = compare(a, list(reversed(b)))
        all_rows, picks = report["all"][label], report["nominated"][label]
        assert (all_rows["rows"], all_rows["no_lot"], all_rows["gross_over"]) == (5, 1, 1)
        assert (all_rows["gross_fit"], all_rows["base_fit"], all_rows["extra_fit"]) == (3, 2, 1)
        assert (all_rows["commission_blocked"], all_rows["fixed_only_blocked"],
                all_rows["combined_blocked"]) == (1, 1, 2)
        assert (picks["rows"], picks["gross_fit"], picks["fixed_only_blocked"],
                picks["commission_blocked"], picks["extra_fit"]) == (2, 1, 1, 0, 0)
        checked += 4
    for altered in (b[:-1], b + b[:1],
                    [dict(b[0], nominated=True), *b[1:]],
                    [dict(b[0], gross=D(".819")), *b[1:]],
                    [dict(b[0], minimum=b[0]["minimum"] - D(".000001")), *b[1:]],
                    [dict(b[0], first_cent=82), *b[1:]],
                    [*b[:-1], dict(b[-1], minimum=D(0))]):
        try:
            compare(a, altered)
        except ValueError:
            checked += 1
        else:
            raise AssertionError("contradictory pairing accepted")
    return checked
