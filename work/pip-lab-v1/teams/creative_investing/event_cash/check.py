"""Author's integer-cent cross-check, separate from the decimal publisher."""
import json
from pathlib import Path


def cents(value):
    return round(value * 100)


def check_trade(entry, exit_mark, cap, bp, fixed):
    charge = lambda gross: fixed + (gross * bp + 5000) // 10000
    n = 0
    while (n+1)*entry + charge((n+1)*entry) <= cap:
        n += 1
    cost = n*entry + charge(n*entry)
    realized = n*exit_mark - charge(n*exit_mark) - cost
    return n, cost, realized - (max(0, realized)+2)//4


data = json.loads(Path(__file__).with_name("Summary.json").read_text(encoding="utf-8"))
count = rows = 0
for timing, t, i in [("announcement",5170,5954), ("warning",3265,3435)]:
    for label, cap, bp, fee in [("base",400000,20,200), ("stress",400000,75,1000),
                                ("concentrated",2000000,20,200)]:
        result = data[timing][label]
        outcomes = [check_trade(t,5420,cap,bp,fee), check_trade(i,1550,cap,bp,fee)]
        for leg, (n, cost, gain) in zip(("twitter", "irobot"), outcomes):
            saved = result[leg]
            assert n == saved["shares"] and cost == cents(saved["basis"])
            assert gain == cents(saved["after_reserve"])
            count += 1
        gain1, gain2 = [a[2] for a in outcomes]
        assert cents(result["end_cash_if_sold"]) == 4000000 + gain1 + gain2
        assert cents(result["no_sale"]["cash"]) == 4000000 + gain1 - outcomes[1][1]
        assert result["no_sale"]["account_value"] is None
        for row in result.get("monthly", []):
            month = row["month"]
            early = timing == "announcement"
            own1 = ("2022-04" if early else "2022-07") <= month < "2022-10"
            own2 = ("2022-08" if early else "2023-11") <= month < "2024-01"
            basis = own1 * outcomes[0][1] + own2 * outcomes[1][1]
            profit = (month >= "2022-10") * gain1 + (month >= "2024-01") * gain2
            assert cents(row["open_basis"]) == basis
            assert cents(row["cash"]) == 4000000 + profit - basis
            assert cents(row["gain"]) == {"2022-10":gain1, "2024-01":gain2}.get(month,0)
            assert (row["total_if_fully_closed"] is None) == (basis > 0)
            rows += 1
assert (count,rows) == (12,88)
print(f"Checked {count} position calculations and {rows} account-month records.")
