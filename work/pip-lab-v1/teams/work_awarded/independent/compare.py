"""Compare independent cohort estimates to the supplied lead files, all in cents."""
from rebuild import HERE, case, PRICES, VOLUMES, ceiling
from decimal import Decimal
from hashlib import sha256
from json import loads,dumps

lead=HERE.parent

def read(name):
    return loads((lead/name).read_text(encoding="utf-8"),parse_float=Decimal)


def money(cents):
    return Decimal(cents)/100 if cents is not None else None


def test_map(observed,expected,group):
    assert set(observed)==set(expected), (group,set(observed)^set(expected))
    for key in expected:
        assert expected[key] == observed[key], (group,key,expected[key],observed[key])
        counts[group] = counts.get(group,0)+1


def expected_summary(s, t):
    b = s['y1']
    return dict(
        price=s['price'],requested=s['wins'],test=t,peak_hours=s['max_h'],within_time=s['fits'],
        orders=b['starts'],unpaid=b['unpaid'],collected=b['paid'],year_gross=b['paid']*s['price'],
        year_receipts=money(b['receipts_cents']),year_costs=money(b['expenses_cents']),
        year_cash=money(b['cash_cents']),year_hours=b['hours'],year_net=money(b['profit_cents']),
        later_cash=money(s['later_cash_cents']),later_net=money(s['later_cents']),
        later_each=money(s['later_cents'])/4,year_losses=s['first_profit']['losses'],
        later_losses=s['last_profit']['losses'],year_hits=s['first_profit']['hits'],
        later_hits=s['last_profit']['hits'],year_cash_hits=s['first_cash']['hits'],
        later_cash_hits=s['last_cash']['hits'],worst_net=money(s['all_profit']['worst_cents']),
        worst_cash=money(s['all_cash']['worst_cents']),outstanding12=money(b['pending_cents']),
        outstanding16=money(s['y16']['pending_cents']),float16=money(s['cash_needed_cents']),
        year_cash_ok=s['fits'] and s['hit_cash'],year_net_ok=s['fits'] and s['hit_profit'],
        both_ok=s['pass_test'])


def expected_month(m, price, risk, worst):
    return dict(month=m['month'],inquiries=20 if m['month']>1 and risk not in ("idle","empty") else 0,
                orders=m['starts'],writeoffs=m['unpaid'],settled=m['paid'],gross=price*m['paid'],
                receipts=money(m['receipts_cents']),costs=money(m['expenses_cents']),cash=money(m['cash_cents']),
                hours=m['hours'],net=money(m['profit_cents']),outstanding=money(m['pending_cents']),cash_float=money(-worst))


risks = dict(standard="base",one_unpaid="unpaid",half="half",slow="slow",delay="late",joint="joint",
             no_inquiries="empty",idle="idle")
keys = {(p,n,t) for p in PRICES for n in VOLUMES for t in list(risks)[:6]}
keys.update([(0,0,'idle'),(500,0,'no_inquiries')])
summaries = read("Results.json")
ledger = read("Ledger.json")
hurdles = read("Hurdles.json")
assert len(ledger)==len(summaries)==len(keys)==182
counts = {}
for s, active in zip(summaries,ledger):
    assert active['summary']==s
    p,n,t=s['price'],s['requested'],s['test']
    keys.remove((p,n,t))
    expected,monthly=case(p,n,risks[t])
    test_map(s,expected_summary(expected,t),"summary")
    assert len(active["months"])==16
    worst=0
    for month,independent in zip(active["months"],monthly):
        worst=min(worst,independent["pre_cents"])
        test_map(month,expected_month(independent,p,risks[t],worst),"monthly")
assert not keys
assert len(hurdles['price_cases'])==5 and len(hurdles['capacity'])==10
for p, row in zip(PRICES,hurdles['price_cases']):
    target = dict(price=p)
    for t in ("standard","one_unpaid"):
        options = [case(p,n,risks[t])[0] for n in range(21)]
        for source, dest in (("hit_cash","year_cash_ok"),("pass_test","both_ok")):
            target[t+"_"+dest] = next((o["wins"] for o in options if o["fits"] and o[source]),None)
    test_map(row,target,"minimum_orders")
for n, row in enumerate(hurdles["capacity"],1):
    b=case(500,n,"base")[0]
    unpaid=case(500,n,"unpaid")[0]
    y=b['y1']
    minprice=ceiling((y["expenses_cents"]+4000*y["hours"])*125,y["paid"]*98)
    target = dict(orders=n,active_hours=b["max_h"],year_break_even=money(minprice),
                  year_cash=money(b['cash_price_cents']),year_net=money(b['price_cents']),
                  year_net_with_loss=money(unpaid['price_cents']))
    test_map(row,target,"minimum_prices")

final=dict(cases=len(summaries),months=len(ledger)*16,checks=counts,total=sum(counts.values()),discrepancies=0,
           summary_ledger_pairs=len(summaries),source_sha256={name:sha256((lead/name).read_bytes()).hexdigest() for name in
           ["Plan.md","model.py","Results.json","Ledger.json","Hurdles.json"]})
print(final)
(HERE / "Comparison.json").write_text(dumps(final,indent=2)+"\n",encoding="utf-8")
