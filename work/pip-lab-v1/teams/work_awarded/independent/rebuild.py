"""Reconstruct PIP-303 Run A from the frozen plan using cumulative cohort counts.
All units below are integers in cents or whole hours. Never import lead code.
"""
from pathlib import Path
from csv import DictWriter
from hashlib import sha256
import json

HERE = Path(__file__).resolve().parent
PLAN_SHA = "ACCE96B7ECAA9D44BAA279882D19B18466B559D2F2A64C40DBBE23BA8DEDA72D"
assert sha256((HERE.parent / "Plan.md").read_bytes()).hexdigest().upper() == PLAN_SHA
PRICES = 95, 250, 500, 750, 1250
VOLUMES = 0, 1, 2, 4, 6, 8
RISKS = "base", "unpaid", "half", "slow", "late", "joint", "empty", "idle"


def ceiling(a, b):
    return -(-a // b) if b else None


def case(price, wins, risk):
    funded = risk not in ["empty", "idle"]
    target = wins if funded else 0
    if risk in ("half", "joint"):
        target //= 2
    honored = max(target - int(risk in ("unpaid", "joint")), 0)
    lag = 1 + int(risk in ("late", "joint"))
    duration = 9 if risk in ("slow", "joint") else 6
    work = duration * target
    ongoing = 10 * int(risk != "idle") + 5 * int(funded)
    fixed = 1500 * int(risk != "idle")
    start = 8 * int(risk != "idle")
    # 80% x 98% = 98/125
    penny = price * 100 * 98
    assert penny % 125 == 0
    settled = penny // 125

    def as_of(month):
        active = max(month - 1, 0)
        mature = max(active - lag, 0)
        expense = month * fixed + active * target * 500
        hours = int(month > 0) * (start + 10 * int(risk != "idle")) + active * (ongoing + work)
        received = mature * honored * settled
        return {
            "starts": active * target, "paid": mature * honored,
            "unpaid": active * (target - honored),
            "pending": (active - mature) * honored,
            "pending_cents": (active - mature) * honored * settled,
            "receipts_cents": received, "expenses_cents": expense, "hours": hours,
            "cash_cents": received - expense, "profit_cents": received - expense - 4000 * hours,
        }

    totals = [as_of(month) for month in range(17)]
    year, final = totals[12], totals[16]
    rows = []
    for month in range(1,17):
        old, new = totals[month-1], totals[month]
        # Outstanding balances are point-in-time. Other values are monthly movements.
        row = {name: value - (old[name] if not name.startswith("pending") else 0) 
               for name, value in new.items()}
        row["pre_cents"] = old["receipts_cents"] - new["expenses_cents"]
        row["month"] = month
        rows.append(row)
    peak_h = max(x["hours"] for x in rows)
    floor = min(x["pre_cents"] for x in rows)
    y1price = ceiling((4800000 + year['expenses_cents'] + year['hours'] * 4000) * 125,year['paid']*98)
    y1cashprice = ceiling((4800000 + year['expenses_cents']) * 125,year['paid']*98)
    later = final['profit_cents']-year['profit_cents']
    result = dict(price=price, wins=wins, risk=risk, y1=year,
                  later_cents=later, later_cash_cents=final['cash_cents']-year['cash_cents'],
                  later_hours=final['hours']-year['hours'],y16=final,
                  max_h=peak_h, cash_needed_cents=-floor, price_cents=y1price, cash_price_cents=y1cashprice,
                  hit_cash=year["cash_cents"]>=4800000,hit_profit=year['profit_cents']>=4800000,
                  fits=peak_h<=80, later_hit=min(row["profit_cents"] for row in rows[12:])>=400000)
    for series in ("cash", "profit"):
        for tag, subset in (("first", rows[:12]), ("last", rows[12:]), ("all", rows)):
            profits = [row[series+"_cents"] for row in subset]
            result[tag+"_"+series] = dict(worst_cents=min(profits), hits=sum(p>=400000 for p in profits), losses=sum(p<0 for p in profits))
    result["pass_test"] = result["fits"] and result["hit_profit"] and result["later_hit"]
    return result, rows


def json_output(name, data):
    (HERE/name).write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n", encoding="utf-8")


def rebuild():
    tests = []
    monthly = []
    for price in PRICES:
        for wins in VOLUMES:
            for risk in RISKS:
                test, rows = case(price,wins,risk)
                tests.append(test)
                monthly.extend([dict(price=price,wins=wins,risk=risk,**row) for row in rows])
    json_output("Cases.json", tests)
    with (HERE / "Monthly.csv").open("w",encoding="utf-8",newline="") as out:
        writer = DictWriter(out,fieldnames=monthly[0].keys())
        writer.writeheader()
        writer.writerows(monthly)
    hurdles=[]
    for p in PRICES:
        for risk in ["base","unpaid","slow","late","joint"]:
            pool=[case(p,n,risk)[0] for n in range(21)]
            def find_metric(name):
                return next((x['wins'] for x in pool if x['fits'] and x[name]),None)
            hurdles.append(dict(price=p,risk=risk,cash=find_metric('hit_cash'),annual=find_metric('hit_profit'),joint=find_metric('pass_test')))
    json_output("Hurdles.json",hurdles)
    print("Reference",next(t for t in tests if t['price']==500 and t['wins']==4 and t['risk']=='base'))
    print("Annual economic target with four later months, capacity checked", [h for h in hurdles if h['joint']])
    print("Reference after one unpaid, slower delivery, launch delay")
    print([(x["risk"], x['y1']['profit_cents']/100) for x in tests if x["price"]==500 and x["wins"]==4])
    print("Samples below have repeated controls for matching only",len(tests),len(monthly))


if __name__ == "__main__":
    rebuild()
