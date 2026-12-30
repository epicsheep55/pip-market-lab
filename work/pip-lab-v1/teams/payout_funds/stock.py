"""Matched NVDA withdrawal challenge declared in StockPlan.md. Offline only."""
from decimal import Decimal as D, ROUND_CEILING
from hashlib import sha256
import json
from study import CAP, NEED, CASES, ROOT, prices, month_ends, money, dump, mult, events


def sell_down(start, count, c, haircut, fractions, floor, label):
    px = prices["NVDA", start][0]
    q = CAP / (px * (1 + c))
    if not fractions:
        q = D(int(q))
    cash = CAP - q * px * (1 + c)
    fees, payouts, dividends = q * px * c, D(0), D(0)
    checks, sales = 0, 0
    pending = {}
    missed = breached = first_missing = first_zero = None
    rows = []
    summary = dict(entry=start, entry_shares=money(q, 8), residual=money(cash), entry_fee=money(fees),
                   fractions=fractions, withdrawal_floor=money(floor), calendar_months=count, checkpoints={})
    prev = start
    for i, day in enumerate(month_ends(start, count), 1):
        if ("NVDA", day) not in prices:
            first_missing = day
            break
        px, origin = prices["NVDA", day]
        # Accrue the cash for shares held on the actual record date. A subsequent
        # sale before payment never reduces a previously earned dividend.
        for rec, (_, paid, gross) in events["NVDA"].items():
            if prev < rec <= day:
                assert paid not in pending
                pending[paid] = q * mult("NVDA", prev, rec) * gross * (1 - haircut)
        q *= mult("NVDA", prev, day)
        credit = sum((pending.pop(d) for d in list(pending) if d <= day), D(0))
        cash += credit
        dividends += credit
        unit_proceeds = px * (1-c)
        before = cash + q * unit_proceeds
        target = min(NEED, max(D(0), before-floor))
        shortage = max(D(0), target-cash)
        sell = shortage / unit_proceeds
        if not fractions:
            sell = sell.to_integral_value(rounding=ROUND_CEILING)
        sell = min(sell, q)
        sales += int(sell > 0)
        fees += sell * px * c
        q -= sell
        cash += sell * unit_proceeds - target
        if abs(cash) < D("1e-16"):
            cash = D(0)
        if abs(q) < D("1e-16"):
            q = D(0)
        assert cash >= 0 and q >= 0
        result = cash + q * unit_proceeds
        assert abs(before-target-result) < D("1e-12")
        if floor > 0 and target > 0:
            assert result >= floor - D("1e-12")
        checks += int(target == NEED)
        payouts += target
        if target < NEED and missed is None:
            missed = day[:7]
        if result < CAP - D("1e-12") and breached is None:
            breached = day[:7]
        if result < D("1e-12") and first_zero is None:
            first_zero = day[:7]
        rows.append(dict(scenario=label, start=start, fraction=int(fractions), floor=int(floor),
                         month=day[:7], raw_mark=money(px), source=origin, distribution_received=money(credit, 6),
                         unpaid=money(sum(pending.values()),6), net_before=money(before), shares_sold=money(sell,8),
                         sale_cost=money(px * c * sell, 6), paid_out=money(target), gap=money(NEED-target),
                         shares_left=money(q,8), cash=money(cash,6), net_left=money(result)))
        if i in {12,16,24}:
            summary["checkpoints"][str(i)] = dict(end=day, full_checks=checks, paid=money(payouts),
                remaining=money(result), pending=money(sum(pending.values())), first_miss=missed,
                first_below_40k=breached, first_zero=first_zero, profit_with_sale=money(result + payouts - CAP),
                fees_including_exit=money(fees + q * px * c), dividends_received=money(dividends,6),
                sales=sales, cash_left=money(cash,6), shares_left=money(q,8),
                lowest=money(min(r["net_left"] for r in rows)), lowest_month=min(rows,key=lambda r:r["net_left"])["month"])
        prev = day
    summary["missing_month"] = first_missing
    return summary, rows


def main():
    outputs, journal = {}, []
    for tag, (c, cut) in CASES.items():
        for start, n in [("2023-10-31",24), ("2024-10-31",12)]:
            for fractional in (False, True):
                if fractional and cut:
                    continue
                for floor in [D(0),CAP]:
                    name = "_".join((start[:4], tag, "fractional" if fractional else "whole", str(floor)))
                    out, rows = sell_down(start, n, c, cut, fractional, floor, tag)
                    outputs[name] = out
                    journal.extend(rows)
    dump("StockSales.csv", journal)
    names = ["StockPlan.md","study.py","stock.py","Nvidia.csv","Marks.csv",
             "cash/stock.csv","filings/stock.csv","control/stock.csv"]
    totals = dict(authorization=False,actual_trades=0, exploratory_matched_control=True, rows=len(journal),
                  hashes={p:sha256((ROOT / p).read_bytes()).hexdigest() for p in names}, simulations=outputs)
    (ROOT/"Stock.json").write_text(json.dumps(totals,indent=2)+"\n",encoding="utf-8")
    print(len(journal), "monthly ledger rows across",len(outputs),"overlapping sensitivities")


if __name__ == "__main__":
    main()
