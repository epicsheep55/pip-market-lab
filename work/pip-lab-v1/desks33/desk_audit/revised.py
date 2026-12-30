"""Recheck economic data in the current draft, without relying on CSS, labels or page hashes."""
from collections import defaultdict
from decimal import Decimal as D, ROUND_CEILING
from fractions import Fraction
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
import csv
import json
import runpy

HERE=Path(__file__).resolve().parent
DESK=HERE.parent
PAGE=DESK/"operator/portal/draft/Pip.html"
BASE=runpy.run_path(str(HERE/"verify.py"))
read,check,cents=map(BASE.__getitem__, ("read","check","cents"))


class Packet(HTMLParser):
    def __init__(self):
        super().__init__()
        self.mode=None
        self.data=[]
        self.code=[]

    def handle_starttag(self, tag, attrs):
        if tag=="script":
            self.mode=self.data if dict(attrs).get("id")=="packet" else self.code
    def handle_endtag(self, tag):
        if tag=="script":
            self.mode=None
    def handle_data(self, data):
        if self.mode is not None:
            self.mode.append(data)


def market_values(p):
    baseline = BASE["coverage"](p)
    paths = BASE["paths"](p)
    outcomes = BASE["outcomes"](p)
    expected={key:v["retained"] for key,v in outcomes["stock_rule"].items()}
    check(p["stockDelta"]==expected,"Rounded balances substituted for trial results")
    months=defaultdict(list)
    with (DESK/"diversify/Months.csv").open(encoding="utf-8-sig",newline="") as f:
        for m in csv.DictReader(f):
            key="/".join(m[k] for k in ("span","policy","cost"))
            if key in p["paths"]:
                months[key].append(cents(m["cash"]))
    for k,v in p["paths"].items():
        check([cents(x) for x in v["available"]] == [D(40000)]+months[k],"Free cash differs from ledger")
    diffs={}
    for source in read("diversify/Summary.json")["comparisons"]:
        k=source["span"]+"/Rotate/"+source["cost"]
        path=p["paths"][k]
        check(path["difference"]==source["rotate_less_split_usd"] and
              path["without_best"]=={"asset":source["best_asset"],"end":source["excluded_end_usd"]},
              "Concentration or fee comparison")
        diffs[k]=path["difference"]
    check(len(diffs)==4,"Four paired cost cases")
    check(p["route"]==read("route_roles/Summary.json")["coverage"],"Route results")
    hist=read("dependence/Summary.json")
    check(all(p["history"][k]==hist[k] for k in ("public_day","dependence")),"Archive totals")
    check(p["replay"]["roles"]==read("crypto/Result.json")["roles"],"Role counts")
    return dict(coverage=baseline,marked_points=paths["marked_observations"],
                cash_points=sum(map(len,months.values())),rotation_differences=diffs,
                effect_usd=expected,partial_payments=outcomes["partial_payments"],
                withdrawn=outcomes["paid_usd"],residual=outcomes["residual_usd"])


def property_values(p):
    source=read("property/Result.json")
    thresholds={}
    for mode,fields in [
        ("direct","annual_cash_ils minimum_reserve_ils ending_usd gain_usd"),
        ("listed","receipt_ils income_ils returned_capital_ils ending_usd gain_usd spent_ending_usd")]:
        shown={e["id"]:e for e in p["property"][mode]}
        check(len(shown)==len(p["property"][mode])==4,"Property coverage")
        for item in source[mode]:
            if item.get("vacant")==12:continue
            code=item.get("mode","stress" if item.get("stress") else str(item.get("vacant")))
            row=shown.pop(code)
            check(row["stress"] is (code=="stress") and item["actual_proceeds"] is None,"Shock or real sale")
            for k in fields.split():
                source_amount=Fraction(item[k])
                check(abs(Fraction(str(row[k]))-source_amount)<Fraction(1,10**7),"Property cash change")
            if mode=="direct":
                n=12-item["vacant"]
                sufficient=(D(15768)/n).quantize(D("0.01"),rounding=ROUND_CEILING)
                check(sufficient==D(str(row["rent_needed_ils"])) and
                      (sufficient-D("0.01"))*n < 15768 <= sufficient*n,"Rent shortfall or excess")
                thresholds[code]=str(sufficient)
        check(not shown,"Unexpected scenario")
    return thresholds


def income_values(p,script):
    # Only numerical literals matter here. Their prose and order are free to change.
    cards={e["id"]:e for e in p["cards"]}
    for folder in ("property","rights","routes","reserves"):
        for e in read(folder+"/Cards.json"):
            card=cards.pop(e["id"])
            check(card["folder"]==folder and e["basis"]=="assumption", "Misattributed model")
    check(not cards,"Extra model")
    rights=read("rights/Result.json")
    cost=rights["assumed_all_in_cost"]
    rec=rights["scenarios"]
    y1=sum(x["net"] for x in rec["royalty"] if x["receipt_month"] and x["receipt_month"]<=12)
    later=sum(x["net"] for x in rec["royalty"] if x["receipt_month"]==13)
    equity=rights["portfolios"]["equity_half"]["single"]["by12"]["received"]
    reserve=read("reserves/USD.json")["cases"]["40000-80-base-payout"]["rows"][0]
    check((cost,y1,later,cost-y1-later,equity,cost-equity,reserve["cash"],reserve["fee"])==
          (101000,74088,21168,5744,11760,89240,409400,600),"Rights or reserve timing")
    service=read("routes/Result.json")
    a=service["service"]["cases"]["base"]["ledger"]
    b=service["partnership"]["scenarios"]["base"]
    first=[sum(x["net_cents"] for x in a[:12]),sum(b["monthly_cents"][:12])]
    work=[sum(x["hours"] for x in a[:12]),sum(b["hours"][:12])]
    after=[n-2500*h for n,h in zip(first,work)]
    check(first==[4007000,4366000] and work==[936,852] and after==[1667000,2236000]
          and a[5]["net_cents"]==428200 and b["monthly_cents"][2]==436600,"Service assumptions")
    ticket=read("../world33/challenge/cash_terms/Receipt.json")
    check(ticket["ticket_cost"]==200 and ticket["pool_limit"]==120000 and ticket["units"]==500
          and ticket["original"][-1]["ticket_cash"]==240
          and ticket["qualifying_derivative_after_recoupment"]["ticket_for_100000_net"]==4,
          "Movie ticket")
    text=script.replace(",","")
    for value in (740.88,211.68,57.44,892.40,117.60,4094,4282,4366,40070,43660,16670,22360,120000,240):
        literal=(f"{value:.2f}" if isinstance(value,float) else str(value))
        check("$"+literal in text,"Missing contextual amount "+literal)
    return dict(royalty_through_12_cents=y1,royalty_late_cents=later,equity_remaining_cents=cost-equity,
                service_net_of_time_cents=after,cards=len(p["cards"]))


def audit():
    parser=Packet()
    raw=PAGE.read_bytes()
    parser.feed(raw.decode("utf8"))
    p=json.loads("".join(parser.data))
    return dict(page=sha256(raw).hexdigest(),market=market_values(p),property_minima_ils=property_values(p),
                income=income_values(p,"".join(parser.code)))


if __name__=="__main__":
    print(json.dumps(audit(),sort_keys=True))
