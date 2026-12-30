"""Independent calendar-year attribution. Run after check(result, marks)."""
from fractions import Fraction as F


def annual(result, marks):
    """Return only full-payment calendar years, with exact nominal capital attribution."""
    assert result["research_only"] is True and result["orders"] == 0
    assert result["actual_eligibility"] is None
    assert result["study"] == "VNQ"
    assert result["assumptions"]["sales_are_simulated"] is True
    assert result["assumptions"]["cases_overlap"] is True
    assert result["assumptions"]["target_monthly_cents"] == 400_000
    assert result["source"]["distributions_verified"] is False
    assert result["source"]["raw_trade_prices"] is False
    assert len(marks) == 139
    rows = [r for r in result["cases"] if r["window"] in {str(y) for y in range(2015, 2026)}]
    assert len(rows) == 22
    completed = []
    # Independently solved entry and regular gross withdrawal, in cents.
    for bps, opening, gross in ((5, 3_997_901, 400_301), (20, 3_991_916, 400_902)):
        def fee(sale):
            return 100 + (sale * bps + 9999) // 10000
        assert opening + fee(opening) == 4_000_000
        assert gross - fee(gross) == 400_000
        for y in range(2015, 2026):
            row, = (r for r in rows if r["window"] == str(y) and r["fee_bps"] == bps)
            i = 12 * (y - 2015)
            assert row["opening"] == marks[i][0] and row["last"] == marks[i+12][0]
            assert row["months"] == 12 and row["eligible_model"] is True
            value = F(opening)
            charges = paid = 0
            # Work forward in market value, independently of the unit ledger.
            for month in range(i+1, i+13):
                value *= F(marks[month][1]) / F(marks[month-1][1])
                final = month == i+12 or value < gross
                sale = int(value) if final else gross
                credit = sale - fee(sale)
                assert credit >= 0
                charges += fee(sale)
                paid += int(credit >= 400_000)
                if final:
                    residual = credit - 400_000 * int(credit >= 400_000)
                    break
                value -= sale
            target = row["target"]
            assert target["paid_months"] == paid and target["paid_cents"] == paid * 400_000
            assert target["ending_cents"] == residual and target["sale_fees_cents"] == charges
            assert target["simulated_sales"] == month - i
            assert target["first_miss"] == (None if paid == 12 else marks[i+paid+1][0][:7])
            if paid == 12:
                used = 4_000_000 - residual
                gain = 4_800_000 + residual - 4_000_000
                assert used + gain == 4_800_000
                completed.append(dict(year=y, fee_bps=bps, residual_cents=residual,
                                      consumed_cents=used, gain_cents=gain))
    return completed
