"""Alternative closed-form checks and exploratory constraint. Offline, Python 3.12."""
from decimal import Decimal as D
from pathlib import Path
import json

here=Path(__file__).resolve().parent
source=json.loads((here/"Results.json").read_text(encoding="utf-8"))
common=json.loads((here.parent/"Cashflows.json").read_text(encoding="utf-8"))["cases"]["tenders"]
# Geometric sum of subscriber months before reaching the cap
for key, new, loss in [("base",2,D("0.05")), ("stress",1,D("0.10"))]:
    def seats(k):
        return new/loss*(k-(1-loss)*(1-(1-loss)**k)/loss)
    assert (seats(16)-seats(15))<24
    def net(k):
        return seats(k-1)*D("280.25")-seats(k)*45-k*(860+new*275)-960
    for group,value in [("year_one",net(12)),("months_13_16",net(16)-net(12))]:
        assert abs(value-D(str(source[key][group]["economic_net"])))<D(".0001")
    if key=="base":
        assert abs(net(12)-D(str(common["base"]["year1_net"])))<D(".005")
        assert abs(net(16)-D(str(common["base"]["net16"])))<D(".005")
    else:
        severe=seats(10)*D("224.2")-seats(12)*45-12*D("1272.5")-960
        assert abs(severe-D(str(common["stress"]["year1_net"])))<D(".005")
    print(key, "12 and 16 months", round(net(12),2),round(net(16),2))

paying=23
# $295 less 5%, $5 fulfilment cash, $35/new and 5% replacement.
after_cash=(295*D("0.95")-5-35*D(".05"))*paying-60
service_and_sales=paying*(1+6*D(".05"))
baseline=after_cash-(service_and_sales+20)*40-80
assert baseline==D(str(common["scale"]["after_costs_at_threshold"]))
for lists in [1,paying]:
    screens=lists*4*3
    screening=D(screens)/3
    hours=service_and_sales+max(20,screening)
    allowed=(20+(baseline-4000)/40)*60/screens
    print(lists, "lists", screens, "screens", hours, "total hours",
          after_cash-40*hours-80, "surplus", round(allowed,4),"max min/screen")
    assert after_cash-40*hours-80==(D("4154.5") if lists==1 else D("1274.5"))
