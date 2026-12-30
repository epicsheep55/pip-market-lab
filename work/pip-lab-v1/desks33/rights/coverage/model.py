"""Fictional quarterly revenue right, in integer US cents per lot.

No cash is available before receipt_month. The contract cap is spent on
allocation, including money subsequently written off. Short allocations lapse.
"""

_SALES = (2_400_000, 2_000_000, 1_600_000, 1_200_000)
_CAP = 135_000


def _floor(cents, bps):
    return cents * bps // 10_000


def _fee(cents):
    return (cents * 200 + 9_999) // 10_000


def _allocate(available, entitlement, junior):
    """Reserve has already been taken. No smaller claim carries to a later period."""
    lender = min(available, 500_000) if junior else 0
    participant = min(available - lender, entitlement)
    if not junior:
        lender = min(available - participant, 500_000)
    return participant, lender, available - lender - participant


def _path(*, junior=False, sales_bps=10_000, lag=1, recovery_bps=None):
    rows = []
    remaining = _CAP
    for q, sale in enumerate(_SALES, 1):
        defaulted = recovery_bps is not None
        gross = 0 if defaulted and q > 3 else _floor(sale, sales_bps)
        refunds = _floor(gross, 1000)
        eligible = gross - refunds
        reserve = min(eligible, 1_000_000)
        claim = _floor(eligible, 250)
        limited = min(claim, remaining)
        allocated, lender, residual = _allocate(eligible - reserve, limited, junior)
        remaining -= allocated
        collected, month = allocated, q * 3 + lag
        if defaulted and q == 3:
            collected, month = _floor(allocated, recovery_bps), 15
        fee = _fee(collected)
        rows.append(dict(quarter=q, gross=gross, refunds=refunds, eligible=eligible,
                         reserve=reserve, claim=claim, cap_limited_claim=limited,
                         allocated=allocated, lender=lender, residual=residual,
                         receipt_month=month if collected else None, collected=collected,
                         fee=fee, net=collected-fee, written_off=allocated-collected))
    return rows


def cases():
    """Independent paths. First rank means the participant comes before the lender."""
    return dict(first=_path(), junior=_path(junior=True),
                lower_sales=_path(sales_bps=8000), lag=_path(lag=4),
                default_25=_path(recovery_bps=2500), default_zero=_path(recovery_bps=0))


def test():
    """Independent expected schedules, cash conservation, cap and timing boundaries."""
    def need(test, failure):
        if not test:
            raise ValueError(failure)

    expected = {
        # Gross collections, receipt months, net available by months 12 and 16.
        "first": ((54000, 45000, 36000, 0), (4, 7, 10, None), 132300, 132300),
        "junior": ((54000, 45000, 0, 0), (4, 7, None, None), 97020, 97020),
        "lower_sales": ((43200, 36000, 28800, 0), (4, 7, 10, None), 105840, 105840),
        "lag": ((54000, 45000, 36000, 0), (7, 10, 13, None), 97020, 132300),
        "default_25": ((54000, 45000, 9000, 0), (4, 7, 15, None), 97020, 105840),
        "default_zero": ((54000, 45000, 0, 0), (4, 7, None, None), 97020, 97020),
    }
    paths = cases()
    need(paths.keys() == expected.keys(), "case set")
    for name, rows in paths.items():
        values, months, before, after = expected[name]
        need(tuple(r["quarter"] for r in rows) == (1, 2, 3, 4), "quarter order")
        need(tuple(r["collected"] for r in rows) == values and
             tuple(r["receipt_month"] for r in rows) == months, "cash timing")
        allocated = 0
        for r in rows:
            need(all((k == "receipt_month" and v is None) or type(v) is int and v >= 0
                     for k, v in r.items()), "integer census")
            need(r["gross"] == r["refunds"] + r["eligible"] and
                 r["eligible"] == sum(r[k] for k in ("reserve", "lender", "allocated", "residual")),
                 "cash conservation")
            need(r["allocated"] == r["written_off"] + r["fee"] + r["net"] and
                 r["collected"] == r["fee"] + r["net"], "settlement conservation")
            need(r["fee"] == -(-r["collected"] // 50), "collected fee only")
            need(r["cap_limited_claim"] == min(r["eligible"] // 40, 135000 - allocated)
                 and r["allocated"] <= r["cap_limited_claim"], "allocation cap")
            allocated += r["allocated"]
        for cutoff, target in ((12, before), (16, after)):
            total = sum(r["net"] for r in rows if r["receipt_month"] is not None
                        and r["receipt_month"] <= cutoff)
            need(total == target, "unavailable cash")
    for key, loss in (("default_25", 27000), ("default_zero", 36000)):
        need(paths[key][2]["written_off"] == loss and
             all(value in (0, None) for k, value in paths[key][3].items() if k != "quarter"),
             "default scope")
    need(paths["first"][2]["lender"] == 404000 and paths["junior"][2]["lender"] == 440000
         and paths["first"][3]["cap_limited_claim"] == 0 and
         paths["junior"][3]["cap_limited_claim"] == 27000, "priority versus cap")
    need(_allocate(500003, 8, True) == (3, 500000, 0) and
         _allocate(500003, 8, False) == (8, 499995, 0), "partial priority")
    need([_fee(n) for n in (0, 1, 49, 50, 51)] == [0, 1, 1, 1, 2] and
         _floor(3, 2500) == 0 and _floor(7, 2500) == 1, "subcent rounding")
    return dict(cases=len(paths), quarters=24, cutoff_totals=12, default_paths=2,
                priority_boundaries=2, rounding_boundaries=7)
