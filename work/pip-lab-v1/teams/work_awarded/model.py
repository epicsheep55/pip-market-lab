"""PIP-303 Run A. Hypothetical cash and hours, no network and no external files."""
from decimal import Decimal as D, ROUND_CEILING
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parent
PRICES = [95, 250, 500, 750, 1250]
STARTS = [0, 1, 2, 4, 6, 8]
TESTS = ["standard", "one_unpaid", "half", "slow", "delay", "joint"]
TAKE = D("0.80") * D("0.98")


def simulate(price, starts, test):
    idle = test == "idle"
    n = starts // 2 if test in ("joint", "half") else starts
    loss = int(n > 0 and test in ("one_unpaid", "joint"))
    lag = 2 if test in ("delay", "joint") else 1
    time = 9 if test in ("slow", "joint") else 6
    leads = 0 if test in ("idle", "no_inquiries") else 20
    assert 0 <= n <= leads
    due, rows = {}, []
    balance, low = D(0), D(0)
    for m in range(1, 17):
        contacts = leads if m > 1 else 0
        orders = n if m > 1 else 0
        written_off = loss if m > 1 else 0
        costs = 0 if idle else 15 + 5 * orders
        hours = 0 if idle else 10 + (8 if m == 1 else 0) + contacts // 4 + time * orders
        due[m + lag] = orders - written_off
        paid = due.pop(m, 0)
        receipts = paid * price * TAKE
        cash = receipts - costs
        balance -= costs
        low = min(low, balance)
        balance += receipts
        rows.append(dict(month=m, inquiries=contacts, orders=orders, writeoffs=written_off,
                         settled=paid, gross=paid * price, receipts=receipts, costs=costs,
                         cash=cash, hours=hours, net=cash - 40 * hours,
                         outstanding=sum(due.values()) * price * TAKE, cash_float=-low))
    year = rows[:12]
    later = rows[12:]
    def total(key, period=year):
        return sum(x[key] for x in period)
    def count(key, period, fn):
        return sum(fn(x[key]) for x in period)
    peak = max(x["hours"] for x in rows)
    ok = peak <= 80
    summary = dict(price=price, requested=starts, test=test, peak_hours=peak, within_time=ok,
                   orders=total("orders"), unpaid=total("writeoffs"), collected=total("settled"),
                   year_gross=total("gross"), year_receipts=total("receipts"), year_costs=total("costs"),
                   year_cash=total("cash"), year_hours=total("hours"), year_net=total("net"),
                   later_cash=total("cash",later), later_net=total("net",later), later_each=later[-1]["net"],
                   year_losses=count("net",year,lambda x:x<0), later_losses=count("net",later,lambda x:x<0),
                   year_hits=count("net",year,lambda x:x>=4000), later_hits=count("net",later,lambda x:x>=4000),
                   year_cash_hits=count("cash",year,lambda x:x>=4000),
                   later_cash_hits=count("cash",later,lambda x:x>=4000),
                   worst_net=min(x["net"] for x in rows), worst_cash=min(x["cash"] for x in rows),
                   outstanding12=year[-1]["outstanding"], outstanding16=later[-1]["outstanding"],
                   float16=-low, year_cash_ok=ok and total("cash")>=48000,
                   year_net_ok=ok and total("net")>=48000,
                   both_ok=ok and total("net")>=48000 and min(x["net"] for x in later)>=4000)
    assert total("net",rows) == total("cash",rows) - total("hours",rows)*40
    assert total("cash",rows) == balance
    assert total("receipts",rows)+rows[-1]["outstanding"] == (total("orders",rows)-total("writeoffs",rows))*price*TAKE
    return {"summary":summary,"months":rows}


def price_floor(n, use_time=True, target=48000, unpaid=0):
    if n <= unpaid:
        return None
    # Ten paying cohorts in year 1 but eleven delivery cohorts.
    expense = 12*15 + 11*5*n
    if use_time:
        expense += 40*(18 + 11*(15 + 6*n))
    raw = (expense + target) / (10*(n-unpaid)*TAKE)
    return raw.quantize(D(".01"), rounding=ROUND_CEILING)


def thresholds():
    prices = []
    for price in PRICES:
        row = {"price":price}
        for stress in ["standard","one_unpaid"]:
            for metric in ["year_cash_ok","both_ok"]:
                row[stress+"_"+metric] = next((n for n in range(1,21)
                    if simulate(price,n,stress)["summary"][metric]), None)
        prices.append(row)
    volumes = []
    for n in range(1,11):
        volumes.append(dict(orders=n, active_hours=15+6*n,
                            year_break_even=price_floor(n, target=0),year_cash=price_floor(n,False),
                            year_net=price_floor(n),year_net_with_loss=price_floor(n,unpaid=1)))
        for unpaid, test in [(0,"standard"),(1,"one_unpaid")]:
            threshold = price_floor(n,unpaid=unpaid)
            if threshold is None:
                continue
            assert simulate(threshold,n,test)["summary"]["both_ok"]
            assert not simulate(threshold-D(".01"),n,test)["summary"]["both_ok"]
    return dict(price_cases=prices,capacity=volumes)


def output(filename, obj):
    payload=json.dumps(obj,default=float,indent=2,ensure_ascii=False)+"\n"
    dest=ROOT/filename
    if dest.exists():
        assert dest.read_bytes()==payload.encode(), f"Existing result differs: {filename}"
    else:
        dest.write_bytes(payload.encode())


if __name__=="__main__":
    runs=[simulate(p,n,t) for p in PRICES for n in STARTS for t in TESTS]
    runs.extend([simulate(0,0,"idle"),simulate(500,0,"no_inquiries")])
    output("Ledger.json",runs)
    summary=[x["summary"] for x in runs]
    output("Results.json",summary)
    output("Hurdles.json",thresholds())
    print(len(summary),"cases,",sum(x["both_ok"] for x in summary),"arithmetic cases clear both after labor")
    for x in summary:
        if x["requested"]==4 and (x["price"]==500 or x["test"]=="standard") or x["both_ok"]:
            print(*(x[k] for k in ("price","requested","test","year_cash","year_hours","year_net","later_each","float16","year_losses","year_hits","later_hits")))
