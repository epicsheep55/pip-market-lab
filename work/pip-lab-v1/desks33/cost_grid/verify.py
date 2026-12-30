"""Independent offline audit of the embedded stock cost grid. Never executes HTML or JS."""
from copy import deepcopy
from decimal import Decimal as D, localcontext, ROUND_CEILING, ROUND_FLOOR
from html.parser import HTMLParser
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
PAGE = ROOT.parent / "operator" / "portal" / "draft" / "Pip.html"
BUDGETS = {"8":D("8.00"), "15.85":D("15.85"), "40000":D("40000.00")}
CENT = D("0.01")


def require(valid, message):
    if not valid:
        raise ValueError(message)


class Packet(HTMLParser):
    """Accept only a single embedded packet, independent of the UI shell."""
    def __init__(self):
        super().__init__()
        self.documents = []
        self.active = False

    def handle_starttag(self, tag, attrs):
        if tag == "script" and dict(attrs).get("id") == "packet":
            require(not self.documents and not self.active, "duplicate packet")
            require(dict(attrs).get("type") == "application/json", "wrong packet type")
            self.documents.append("")
            self.active = True

    def handle_data(self, text):
        if self.active:
            self.documents[0] += text

    def handle_endtag(self, tag):
        if tag == "script":
            self.active = False


def unique(items):
    require(len(dict(items)) == len(items), "duplicate JSON key")
    return dict(items)


def extract(html):
    doc = Packet()
    doc.feed(html)
    doc.close()
    require(len(doc.documents) == 1 and not doc.active, "missing or unclosed packet")
    root = json.loads(doc.documents[0], object_pairs_hook=unique)
    require(type(root) is dict and "tickets" in root, "missing tickets")
    return root["tickets"]


def up(x):
    return x.quantize(CENT, rounding=ROUND_CEILING)


def down(x):
    return x.quantize(CENT, rounding=ROUND_FLOOR)


def cents(x):
    require(x == down(x), "inexact local tick")
    return int(x*100)


def oracle(code, budget):
    """Use major USD and ILS amounts throughout, independently of the earlier desk model."""
    us = code == "US"
    price = D("100") if us else D("20")
    step = D("0.001") if us else D(1)
    smallest = D("0.010") if us else D(2)
    floor_fee = D("0.05") if us else D(1)
    ils_per_dollar = D(1) if us else D("3.50")
    keep = D(1) if us else D("0.9975")

    def commission(amount):
        return max(floor_fee, up(amount * D("0.001")))

    def debit(shares):
        gross = up(shares * price)
        return up((gross + commission(gross)) / (ils_per_dollar * keep))

    def credit(shares, mark):
        gross = down(shares * mark)
        return down((gross - commission(gross)) * keep / ils_per_dollar)

    minimum = debit(smallest)
    data = dict(buy=cents(price), count=0, debit=None, even=None, idle=cents(budget),
                minimum=cents(minimum), positive=None, scale=int(1/step))
    if minimum > budget:
        require(code=="IL" and budget==8 and minimum==D("11.75"),"unexpected funding failure")
        # The hypothetical reduced minimum is explanatory text, never a sixth funded path.
        require(debit(1)==D("6.02") and credit(1,D("20.14"))==D("5.45"),"one-share diagnostic")
        return data

    # Begin at the no-charge upper limit. Descend by one allowed step until the full debit fits.
    quantity = (budget * ils_per_dollar // (price * step)) * step
    while debit(quantity)>budget:
        quantity -= step
    cost = debit(quantity)
    require(quantity>=smallest and cost<=budget<debit(quantity+step),"wrong maximum quantity")
    # Nonnegative charges mean quotes below the initial price cannot recover the outlay.
    # A one-tick increase in rounded gross sale can raise its fee by at most one tick.
    mark = price
    while credit(quantity,mark)<cost:
        mark+=CENT
    even=mark
    while credit(quantity,mark)<=cost:
        mark+=CENT
    require(credit(quantity,even-CENT)<cost<=credit(quantity,even),"first covering price")
    require(credit(quantity,mark-CENT)<=cost<credit(quantity,mark),"first strictly profitable price")
    data.update(count=int(quantity/step),debit=cents(cost),idle=cents(budget-cost),
                even=cents(even),positive=cents(mark),rows=[])
    for index in range(201):
        multiplier=D("0.95")+index*D("0.0005")
        px=price*multiplier
        require(px==down(px),"outside local tick grid")
        recovered=credit(quantity,px)
        net=budget-cost+recovered-budget
        require((net>=0)==(px>=even) and (net>0)==(px>=mark),"threshold sign")
        data["rows"].append({"credit":cents(recovered),"net":cents(net)})
    return data


def equal(actual, expected, label="tickets"):
    require(type(actual) is type(expected),label+" type")
    if type(expected) is dict:
        require(actual.keys()==expected.keys(),label+" fields")
        for key in expected:
            equal(actual[key],expected[key],label+"."+key)
    elif type(expected) is list:
        require(len(actual)==len(expected),label+" length")
        for index, item in enumerate(expected):
            equal(actual[index],item,f"{label}[{index}]")
    else:
        require(actual==expected,f"{label} expected {expected}, received {actual}")


def reject_bad(expected):
    count=0
    for mutate in (
        lambda g:g["8"]["IL"].update(rows=[]),
        lambda g:g["8"]["IL"].update(debit=0),
        lambda g:g["8"]["IL"].update(count=1),
        lambda g:g["15.85"]["US"]["rows"][114].update(net=True),
        lambda g:g["40000"]["IL"]["rows"][114].update(net=0),
        lambda g:g["40000"]["US"]["rows"].pop(),
        lambda g:g["15.85"]["IL"].update(even=2111),
        lambda g:g["8"]["US"].update(positive=10139),
        lambda g:g["40000"]["IL"].update(idle=0),
        lambda g:g["8"]["US"]["rows"].reverse(),
        lambda g:g["40000"]["IL"]["rows"][200].update(credit=-1),
        lambda g:g["8"]["US"].update(scale=1),
    ):
        altered=deepcopy(expected)
        mutate(altered)
        try:
            equal(altered,expected)
        except ValueError:
            count+=1
        else:
            raise AssertionError("altered packet accepted")
    return count


def verify():
    actual=extract(PAGE.read_text(encoding="utf-8"))
    with localcontext() as ctx:
        ctx.prec=50
        expected={key:{market:oracle(market,amount) for market in ("US","IL")}
                  for key,amount in BUDGETS.items()}
    equal(actual,expected)
    count=reject_bad(expected)
    report={}
    for key, markets in expected.items():
        for market, item in markets.items():
            if "rows" not in item:
                continue
            nets=[row["net"] for row in item["rows"]]
            first=lambda test:next((i for i,n in enumerate(nets) if test(n)),None)
            report[key+"-"+market]=dict(cover_tick=item["even"],profit_tick=item["positive"],
                 first_cover_index=first(lambda n:n>=0), first_profit_index=first(lambda n:n>0),
                 losses=sum(n<0 for n in nets),flat=nets.count(0),gains=sum(n>0 for n in nets),
                 plus_070_net_cents=nets[114])
    return dict(funded_rows=len(report)*201,ineligible_paths=1,rejected_mutations=count,summary=report)


if __name__=="__main__":
    if not (sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode):
        raise SystemExit("Use Python 3.12 -B -I -S")
    print(json.dumps(verify(),indent=2))
