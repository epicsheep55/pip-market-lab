"""Recheck revised packet, including newly displayed cash and omission tests."""
from collections import defaultdict
from decimal import Decimal as D
from pathlib import Path
import json
import runpy

HOME = Path(__file__).resolve().parent


def verify():
    test = runpy.run_path(str(HOME / "verify.py"))
    output = test["verify"]()
    packet, script, hashes = test["draft"]()
    need, cents = test["require"], test["cents"]
    need(output["sha256"] == hashes, "draft changed during comparison")
    need(packet["stockDelta"] == output["stock"]["correct_delta"] and
         "signed(Number(data.stockDelta[obj.trial]))" in script and
         not output["stock"]["uses_rounded_subtraction"], "display difference")
    months = test["table"]("diversify/Months.csv")
    trades = test["table"]("diversify/Trades.csv")
    starts, winners, counts = {}, {}, 0
    for name, path in packet["paths"].items():
        span, policy, cost = name.split("/")
        def matches(row, strategy=policy):
            return (row["span"], row["cost"], row["policy"]) == (span, cost, strategy)
        cash = [D(40000)] + [cents(m["cash"]) for m in months if matches(m)]
        need(cash == [D(str(v)) for v in path["available"]], "available cash")
        counts += len(cash)-1
        if policy != "Rotate":
            continue
        starts[span + "/" + cost] = str(cash[12])
        need(path["difference"] == output["rotation"]["rotation_minus_split"][span + "/" + cost],
             "displayed difference")
        amounts = defaultdict(D)
        for t in trades:
            if matches(t):
                amounts[t["name"]] += D(t["realized"])
        best = max(amounts, key=amounts.get)
        excluded, = [row for row in months if matches(row, "No"+best) and row["month"] == "2026-06"]
        need(path["without_best"] == {"asset": best, "end": str(cents(excluded["liquid"]))}, "strongest removal")
        winners[span + "/" + cost] = path["without_best"]
    require_text = ("cash(a.available[12])", "withdrawals.payments", "withdrawals.period.paid_months",
                    "40000+r.months*4000", "a.monthly_drawdown_pct")
    need(all(s in script for s in require_text), "missing economic detail")
    return {"revision": hashes, "cash_values": counts, "year_one_rotation_cash": starts,
            "omissions": winners, "displayed_stock_differences": packet["stockDelta"],
            "monthly_values": output["rotation"]["points_excluding_starts"]}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
