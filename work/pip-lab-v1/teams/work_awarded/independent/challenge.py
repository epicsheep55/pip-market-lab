"""Independent sensitivity tests. Values in USD cents or minutes."""
from pathlib import Path
from csv import DictReader
from fractions import Fraction
from math import ceil, floor
from decimal import Decimal, ROUND_HALF_UP
from json import dumps

here = Path(__file__).parent
with (here/'orders.csv').open(encoding='utf-8') as f:
    evidence = list(DictReader(f))
assert len(evidence)==20
assert [(e['source'], e['position']) for e in evidence if e['decision']=='direct']==[('B','2'),('B','5')]
assert len([e for e in evidence if e["decision"]=="scope_only"])==2
revenue = Fraction(98,125)

def cents_to_ask(total):
    return ceil(total/revenue)


def deposit(ask):
    value = ask * revenue
    assert value.denominator==1
    return int(value)


def checkout(ask):
    val=Decimal(ask) * Decimal('1.055') + (350 if ask < 20000 else 0)
    return int(val.quantize(Decimal('1'),rounding=ROUND_HALF_UP))


def owner_one(price):
    orders = int(price>0)
    spend = 4500 + orders*500
    hours = 30 + 8 + 5 + 6*orders
    cash = deposit(price) - spend
    return dict(ask_cents=price, buyer_cents=checkout(price) if orders else 0, hours=hours, costs_cents=spend, 
                receipt_cents=deposit(price), direct_profit_cents=deposit(price)-orders*24500,
                cash_cents=cash, net_cents=cash-hours*4000)


def fragility():
    orders = 8*11
    cash_per_order = deposit(125000)
    receipts = 80*cash_per_order
    overhead = 12*1500 + orders*500
    hours = 8 + 120 + 11*5 + orders*6
    end = receipts-overhead-4000*hours
    excess = end - 4800000
    reversals = floor(excess/cash_per_order)+1
    limit= min(Fraction(80-15,8),Fraction(6)+Fraction(excess,4000*orders))
    return dict(year_cents=end,cushion_cents=excess,hours=hours,reversals=reversals,
                last_pass_cents=end-(reversals-1)*cash_per_order,
                first_fail_cents=end-reversals*cash_per_order,
                max_minutes_per_job=float(limit*60),net_at_extra_30min_cents=end-2000*orders)


def upper_probe():
    # Numerical sensitivities in USD. These labels do not establish currency conversion or order prices.
    result=[]
    for e in evidence:
        if e["decision"] != "direct":
            continue
        price=100*int(e["price_display"].split('–')[1].strip("€"))
        result.append(dict(source=e["source"],position=e["position"],as_if_cents=price,direct_profit_cents=deposit(price)-24500))
    return result


data = {
    'fragile':fragility(),
    'only_order':[owner_one(x*100) for x in [0,95,250,500,750,1250]],
    'direct_break_even_cents':cents_to_ask(24500),
    'one_order_break_even_cents':cents_to_ask(49*4000+5000),
    'sensitivity_only':upper_probe(),
}
rendered=dumps(data,ensure_ascii=False,indent=2)
print(rendered)
(here/'Challenge.json').write_text(rendered+"\n",encoding='utf-8')
