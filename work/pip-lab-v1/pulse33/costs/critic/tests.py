"""Synthetic controls for the independent checker. Pass check.py's check function."""
from calendar import monthrange
from copy import deepcopy
from datetime import date


def _fixture():
    # Constant prices allow a direct cash-only answer without a share ledger.
    months = {"full": 138, "early": 72, "late": 66, "2026-H1": 6, "full_without_best": 138}
    months.update({str(year): 12 for year in range(2015, 2026)})
    marks = []
    for i in range(139):
        year, m = divmod(2014 * 12 + 11 + i, 12)
        marks.append((date(year, m+1, monthrange(year, m+1)[1]).isoformat(), "1.0"))
    cases = []
    for bps, minimum, buy_fee, dd, fee6, fee10 in (
        (5, 2602, 2099, 1050, 2604, 3007), (20, 2605, 8084, 4042, 8585, 8986)
    ):
        row = dict(budget_cents=800, fee_bps=bps, window="full", months=138,
                   eligible_model=False, minimum_debit_cents=minimum,
                   entry=None, hold=None, target=None, limit_end_cents=None, limit_every_cents=None)
        cases.append(row)
        for window, span in months.items():
            first = 2021 if window == "late" else int(window) if window.isdigit() else 2015
            paid = 6 if span == 6 else 9
            fees = fee6 if span == 6 else fee10
            cases.append(dict(row, budget_cents=4_000_000, window=window, months=span,
                eligible_model=True, entry=dict(gross_cents=4_000_000-buy_fee,
                    fee_cents=buy_fee, idle_cents=0),
                hold=dict(ending_cents=4_000_000-2*buy_fee, net_cents=-2*buy_fee, loss_months=1,
                    worst_change_cents=-2*buy_fee, max_drawdown_ppm=dd, sale_fee_cents=buy_fee),
                target=dict(paid_months=paid, first_miss=None if span == 6 else f"{first}-10",
                    ending_cents=4_000_000-buy_fee-paid*400_000-fees, sale_fees_cents=fees)))
    return dict(research_only=True, orders=0, cases=cases), marks


def tests(check):
    conforming, marks = _fixture()
    assert check(conforming, marks) == 34
    tested = 1

    def reject(obj, rows):
        nonlocal tested
        try:
            check(obj, rows)
        except ValueError:
            tested += 1
        else:
            raise AssertionError("altered input accepted")

    for name, value in (("research_only", 1), ("orders", False), ("orders", 1),
                        ("metadata", float("inf")), ("metadata", float("nan"))):
        reject(dict(conforming, **{name: value}), marks)
    rows = conforming["cases"]
    reject(dict(conforming, cases=rows[1:]), marks)
    reject(dict(conforming, cases=rows[1:] + rows[1:2]), marks)
    for index, fields, changed in (
        (0, ("eligible_model",), True), (0, ("target",), {}), (0, ("minimum_debit_cents",), 2601),
        (1, ("entry", "idle_cents"), False), (1, ("entry", "fee_cents"), 2098),
        (1, ("hold", "loss_months"), 0), (1, ("hold", "max_drawdown_ppm"), 1049),
        (1, ("hold", "net_cents"), -4197), (1, ("hold", "sale_fee_cents"), 2098),
        (1, ("target", "paid_months"), 10), (1, ("target", "first_miss"), None),
        (1, ("target", "ending_cents"), 394895), (1, ("target", "sale_fees_cents"), 3006),
        (1, ("limit_end_cents",), 0), (1, ("limit_every_cents",), 0),
    ):
        obj = deepcopy(conforming)
        ptr = obj["cases"][index]
        for field in fields[:-1]:
            ptr = ptr[field]
        ptr[fields[-1]] = changed
        reject(obj, marks)
    reject(conforming, marks[:-1])
    reject(conforming, marks[:2] + marks[1:2] + marks[3:])
    for s in ("0.0", "-1.0", "nan", "inf", "1.00", None):
        reject(conforming, [marks[0], (marks[1][0], s)] + marks[2:])
    # A near-total loss leaves a sale smaller than its fee. Never floor it at zero.
    try:
        check(conforming, [marks[0], (marks[1][0], "1e-06")] + marks[2:])
    except ValueError as exc:
        assert str(exc) == "unsupported sale below fee"
        tested += 1
    else:
        raise AssertionError("unsupported closure not rejected")
    return tested
