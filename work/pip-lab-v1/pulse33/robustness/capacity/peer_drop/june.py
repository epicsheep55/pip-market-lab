"""June 2020 DOGE capacity challenge. Change a single volume in memory only."""
import csv
from datetime import date, timedelta
from fractions import Fraction as F
import io
import json
from pathlib import Path
import runpy

HOME = Path(__file__).resolve().parent
START, ENTRY, END = date(2020,5,4), date(2020,6,2), date(2020,6,30)
DAY = timedelta(days=1)


def _inspect(book, bps, cents, terms):
    # 1% of a dollar amount, in cents, is the original numerical amount.
    low, low_day = min((book[d][1]*book[d][2],d) for d in (START+i*DAY for i in range(28)))
    limit = min(cents, int(low))
    step, qmin, qmax, minimum = terms
    assert step==qmin==minimum==1
    price = book[ENTRY][0]
    qty = (limit*100)//(price*(10000+bps))
    assert qmin<=qty<=qmax and qty*min(price,book[END][1])>=minimum
    assert qty*price*(10000+bps)<=limit*100<(qty+1)*price*(10000+bps)
    prior_buy = book[ENTRY-DAY][2]
    prior_sale = book[END-DAY][2]
    size = str(low_day),limit,qty
    return size, qty*100<=prior_buy, qty*100<=prior_sale


def run():
    if not __debug__:
        raise RuntimeError("assertions required")
    a = runpy.run_path(str(HOME/"audit.py"))
    bars,limits,_ = a["_load"]()
    book, terms = bars["DOGE"], limits["DOGE"]
    raw = a["_pinned"](HOME.parent/"Sizing.csv",a["SIZING"])
    def changed(d, volume):
        return book | {d: (*book[d][:2],F(volume))}
    costs = {}
    for r in csv.DictReader(io.StringIO(raw)):
        if (r["span"],r["budget_usd"],r["month"],r["name"]) != ("Long","40000.00","2020-06","DOGE"):
            continue
        cost = r["cost"]
        assert cost not in costs and r["signal"]=="2020-05-31"
        bps = {"Base":20,"Stress":50}[cost]
        args = bps,int(r["plain_cents"]),terms
        size, buy, sell = _inspect(book,*args)
        day, cents, qty = size
        assert buy and sell and r["status"]=="bought"
        assert (day,cents,qty)==("2020-05-05",int(r["limited_cents"]),F(r["units"]))
        assert _inspect(changed(END-DAY,qty*100),*args)==(size,True,True)
        assert _inspect(changed(END-DAY,qty*100-1),*args)==(size,True,False)
        assert _inspect(changed(ENTRY-DAY,qty*100-1),*args)==(size,False,True)
        costs[cost] = dict(units=qty,ceiling_cents=cents,minimum_day=day,
                           required_prior_volume=qty*100,blocked_at=qty*100-1,
                           sale_headroom=book[END-DAY][2]//100-qty)
    assert set(costs)=={"Base","Stress"}
    return dict(costs=costs,entry_capacity=book[ENTRY-DAY][2]//100,
                exit_capacity=book[END-DAY][2]//100,perturbations=6)


if __name__=="__main__":
    print(json.dumps(run(),sort_keys=True))
