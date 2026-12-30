"""Separate sensitivity to self-consumption. No new observations."""
from itertools import accumulate


def experiment(model):
    production = list(model["metered"](30,"base"))
    rows = []
    for use in range(101):
        invoices = [item["kwh"]*(100-use)*35//100 for item in production]
        received = [0,0] + invoices[:-2]
        debt = [(2_700_000-45_000*i)//200 + 45_000 if i<60 else 0 for i in range(120)]
        free = [r-item["repair"]-item["upkeep"]-p for item,r,p in zip(production,received,debt)]
        opening = 1_777_500
        balances = list(accumulate(free,initial=opening))
        minimum = min(balances)
        shortage = max(0,-minimum)
        # Recompute the whole opening transfer rather than rounding a second transfer.
        required_total = model["entry_need"](2_700_000 + opening + shortage)
        assert model["to_ils"](required_total) >= 2_700_000 + opening + shortage
        assert model["to_ils"](required_total-1) < 2_700_000 + opening + shortage
        rows.append(dict(self_use_percent=use, minimum_local_balance=minimum,
                         lowest_month=balances.index(minimum),
                         first_gap=next((t for t,b in enumerate(balances) if b<0),None),
                         additional_opening_usd=required_total-1_250_000,
                         local_cash_result=balances[-1]-4_477_500))
    ok = [r["self_use_percent"] for r in rows if r["minimum_local_balance"]>=0]
    assert ok == list(range(max(ok)+1)) and max(ok)<100
    assert all(a["minimum_local_balance"]>=b["minimum_local_balance"] and
               a["local_cash_result"]>=b["local_cash_result"] for a,b in zip(rows,rows[1:]))
    assert rows[75]["additional_opening_usd"] + 1_250_000 <= 4_000_000
    return dict(units="USD cents and ILS agorot", whole_percent_steps=len(rows),
                highest_funded=rows[max(ok)], first_short=rows[max(ok)+1],
                all_export=rows[0], baseline=rows[75], examples=[rows[30],rows[75]])


def verify(model, data):
    result=experiment(model)
    for row in result["examples"]:
        base=data["cases"][f"{row['self_use_percent']}-loan-base"]["totals"]
        assert row["local_cash_result"]==base["cash_after_costs_ils"]
        assert row["first_gap"]==base["first_topup"]
        assert max(0,-row["minimum_local_balance"])==base["max_deficit_ils"]
    return result
