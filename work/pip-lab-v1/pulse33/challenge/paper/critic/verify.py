"""Fictional stress cases only. No collection, broker interface, or market packet."""
from collections import Counter, namedtuple
from decimal import Decimal as D, localcontext
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLAN_SHA = "ad68631e7887c19c9c651d893413e4e6b73db933dd08d9285bb8b5daa1fd2030"
MICRO = 10**6
Quote = namedtuple("Quote", "label bid ask bid_units timestamp receipt")
FictionalFill = namedtuple("FictionalFill", "label ref microshares price")
ENTRY = Quote("EXAMPLE", 9990, 10000, 39, 1000, 1100)
LATER = Quote("EXAMPLE", 10300, 10310, 38, 901000, 901100)


def need(ok, name):
    if not ok:
        raise ValueError(name)


def amount(n):
    """Exact cents, including sub-cent charges. Null denotes an unknown value."""
    if n is None:
        return None
    return format(D(n).normalize(), "f")


def positive(n):
    return type(n) is int and n>0


class Fixture:
    """Known opening cost in cents. One invented symbol, with no transaction API."""
    def __init__(self, bp, budget=4000000, requested=390000, displayed=39, cap=None):
        self.rate = D(bp)/10000
        self.budget = D(budget)
        need(all(positive(n) for n in (budget,requested,displayed)), "purchase terms")
        qty = min(requested*MICRO//ENTRY.ask, displayed*MICRO)
        gross = D(qty)*ENTRY.ask/MICRO
        cost = gross*(1+self.rate)
        if gross<100 or cost>budget or (cap is not None and cost>cap):
            qty,cost = 0,D(0)
        self.units = self.open = qty
        self.cost = cost
        self.receipts = D(0)
        self.charged_cost = D(0)
        self.seen = set()
        self.mode = None

    def credit(self, key, qty, price, mode):
        need(self.mode in (None,mode) and key and key not in self.seen,"reused or mixed evidence")
        need(positive(price) and positive(qty) and qty<=self.open,"invalid or excess quantity")
        self.mode = mode
        self.seen.add(key)
        self.open -= qty
        self.receipts += D(qty)*price/MICRO*(1-self.rate)
        self.charged_cost += D(qty)*ENTRY.ask/MICRO*(1+self.rate)
        outstanding = D(self.open)*ENTRY.ask/MICRO*(1+self.rate)
        need(outstanding+self.charged_cost==self.cost, "basis conservation")
        need(self.budget-self.cost+self.receipts==
             self.budget+(self.receipts-self.charged_cost)-outstanding,"cash conservation")

    def quote_only(self,q):
        # All unrelated clock, news, condition and tape checks are assumed to
        # pass in these fictional cases. Never infer a partial fill from size.
        need(self.mode is None,"an observed quote cannot settle an execution remainder")
        if not self.units:
            return "no_entry"
        if q is None:
            return "missing"
        need(type(q) is Quote,"not a quote")
        if q.label!=ENTRY.label:
            return "wrong_symbol"
        if q.timestamp<=ENTRY.timestamp:
            return "old_price"
        if q.receipt<=ENTRY.receipt:
            return "old_observation"
        if not 0<=q.receipt-q.timestamp<=5000:
            return "over_age"
        if not all(positive(n) for n in (q.bid,q.ask,q.bid_units)) or q.ask<q.bid:
            return "invalid"
        if 20000*(q.ask-q.bid)>25*(q.ask+q.bid):
            return "spread"
        if q.bid_units*MICRO<self.open:
            return "insufficient_bid"
        self.credit("one hypothetical sale",self.open,q.bid,"quoted")
        return "fully_priced"

    def confirmed(self,evidence):
        need(type(evidence) is FictionalFill and evidence.label==ENTRY.label and
             type(evidence.ref) is str and bool(evidence.ref.strip()),"synthetic confirmation required")
        self.credit(evidence.ref,evidence.microshares,evidence.price,"synthetic")

    def record(self):
        done = self.units>0 and self.open==0
        free = self.budget-self.cost+self.receipts
        return {"opened_microshares":self.units,"unpriced_microshares":self.open,
                "entry_debit_cents":amount(self.cost),"known_cash_cents":amount(free),
                "sale_credit_cents":amount(self.receipts),"sold_lot_cost_cents":amount(self.charged_cost),
                "sold_lot_gain_cents":amount(self.receipts-self.charged_cost) if self.seen else None,
                "net_account_change_cents":amount(free-self.budget) if done else None,
                "terminal_cents":amount(free) if self.open==0 else None,
                "complete_closures":int(done),"sale_events":len(self.seen)}


def refusal(book, method, argument):
    before = book.record()
    try:
        method(argument)
    except ValueError:
        need(book.record()==before,"refusal changed account")
        return 1
    raise ValueError("bad evidence accepted")


def scenarios(bp):
    under = LATER
    enough = LATER._replace(bid_units=39)
    extra = LATER._replace(bid_units=40)
    cases = {
        "missing":None, "wrong_symbol":enough._replace(label="OTHER"),
        "old_price":enough._replace(timestamp=ENTRY.timestamp),
        "old_observation":enough._replace(receipt=ENTRY.receipt),
        "over_age":enough._replace(receipt=enough.timestamp+5001),
        "invalid":enough._replace(bid_units=True), "spread":enough._replace(ask=10400),
        "insufficient_bid":under, "exact":enough, "extra":extra,
    }
    states = Counter()
    failed = None
    passed = None
    for label,q in cases.items():
        book = Fixture(bp)
        outcome = book.quote_only(q)
        states[outcome] += 1
        r = book.record()
        if label in ("exact","extra"):
            need(outcome=="fully_priced" and r["complete_closures"]==1 and r["sale_events"]==1,
                 "settled sale")
            need(r["unpriced_microshares"]==0 and r["terminal_cents"] is not None,"settled lot")
            if passed is not None:
                need(r==passed,"excess displayed size changed price or quantity")
            passed = r
        else:
            need(outcome==label and r["sale_credit_cents"]=="0" and r["unpriced_microshares"]==39*MICRO,
                 "failed sale")
            need(r["terminal_cents"] is None and r["net_account_change_cents"] is None and
                 r["sale_events"]==r["complete_closures"]==0,"unpriced outcome treated as closed")
            if label=="insufficient_bid":
                failed = r
    need(len(cases)==10 and states["fully_priced"]==2, "coverage")
    midpoint = D((under.bid+under.ask)-(ENTRY.bid+ENTRY.ask))*39/2
    need(midpoint==12090 and failed["sale_credit_cents"]=="0", "midpoint is not proceeds")
    # Separate counterfactual with a synthetic record, not an observation.
    partial = Fixture(bp)
    first = FictionalFill("EXAMPLE","first",38*MICRO,10300)
    rejects = refusal(partial,partial.confirmed,under) + refusal(partial,partial.quote_only,first)
    partial.confirmed(first)
    remainder = partial.record()
    need(remainder["unpriced_microshares"]==MICRO and remainder["complete_closures"]==0 and
         remainder["terminal_cents"] is None and remainder["net_account_change_cents"] is None,
         "partial must remain open")
    need(remainder["sale_events"]==1 and remainder["sale_credit_cents"]!=failed["sale_credit_cents"],
         "partial is observationally distinct")
    if bp==5:
        need((remainder["sale_credit_cents"],remainder["known_cash_cents"],remainder["sold_lot_gain_cents"])
             ==("391204.3","4001009.3","11014.3"),"partial 5 bp")
    if bp==20:
        need((remainder["sale_credit_cents"],remainder["known_cash_cents"],remainder["sold_lot_gain_cents"])
             ==("390617.2","3999837.2","9857.2"),"partial 20 bp")
    rejects += refusal(partial,partial.quote_only,enough)
    for bad in (first, first._replace(ref="wrong",label="OTHER"), first._replace(ref="bad",microshares=True),
                first._replace(ref="over",microshares=MICRO+1), first._replace(ref="none",price=0)):
        rejects += refusal(partial,partial.confirmed,bad)
    partial.confirmed(FictionalFill("EXAMPLE","last",MICRO,10300))
    closed = partial.record()
    need(closed["complete_closures"]==1 and closed["sale_events"]==2 and
         closed["terminal_cents"]==passed["terminal_cents"],"multiple fills, one closure")
    dust = Fixture(bp)
    dust.confirmed(first._replace(microshares=39*MICRO-1))
    need(dust.open==1 and dust.record()["terminal_cents"] is None,"one microshare remains")
    capped = Fixture(bp,displayed=3)
    need(capped.units==3*MICRO and capped.quote_only(under)=="fully_priced","no size multiplier")
    baseline = Fixture(bp,budget=800,requested=100,cap=80)
    need(baseline.quote_only(enough)=="no_entry" and baseline.record()["terminal_cents"]=="800" and
         baseline.record()["complete_closures"]==0,"blocked opening")
    outside = Fixture(bp,budget=800,requested=100)
    need(outside.units==10000 and outside.quote_only(None)=="missing" and
         outside.record()["terminal_cents"] is None,"outside-cap sensitivity")
    return {"per_side_bp":bp,"main_quote_cases":len(cases),"main_quote_outcomes":dict(states),
            "main_complete":states["fully_priced"],"main_open":len(cases)-states["fully_priced"],
            "midpoint_move_cents_diagnostic_only":amount(midpoint),"undersized_quote":failed,
            "invented_partial_confirmation":remainder,"invented_complete_after_last_fill":closed,
            "invalid_evidence_rejections":rejects,"single_microshare_open":True,
            "separate_controls":{"cap_80_cents":"no_entry","100_cents_outside_cap":"open_without_sale",
                                 "displayed_three_units":"three_shares_only"}}


def verify():
    plan = HERE/"../../../operator/paper/Plan.md"
    need(sha256(plan.read_bytes()).hexdigest()==PLAN_SHA,"plan hash")
    with localcontext() as ctx:
        ctx.prec = 60
        rows = [scenarios(bp) for bp in (5,20)]
    return {"research_only":True,"synthetic_only":True,"market_packets_read":0,
            "orders":0,"brokerage_closures":0,"main_quote_cases":20,"main_fully_priced":4,
            "main_open":16,"confirmation_controls_excluded_from_coverage":True,"cases":rows}


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
