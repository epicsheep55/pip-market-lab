"""Index daily terms once. Resolve a feed only on the first unpriced funded lookup."""
from collections import Counter
from decimal import Decimal as D


class LazyBook:
    def __init__(self, feed, source):
        self.feed = feed
        self.source = source
        self.book = None

    def __getitem__(self, ticker):
        if self.book is None:
            self.book = self.source(self.feed)
        return self.book[ticker]


def prior(c, r29, r27, rules):
    days, direct = r29["stock"](c, r27, rules)
    previous = frozenset(days.cache)
    origins, checked = r29["offered"](c, r27["rows"], rules, days)
    assert direct == 2516 and len(previous) == 11024
    assert checked["matched"] == 2949 and checked["added"] == 611
    assert len(days.cache) == 11635
    return Audit(c,days,previous,origins),checked


class Audit:
    def __init__(self, c, days, previous, origins):
        self.c = c
        self.days = days
        self.previous = previous
        self.origins = origins
        self.seen = set()
        self.log = []
        self.origins_used = Counter()

    def lookup(self, info, cash, market):
        c = self.c
        lot = tuple(info[k] for k in ("feed","micro","decision","symbol"))
        assert market.feed == lot[0]
        cap = c.v.terms(cash)
        assert cap == min(D(".62"),cash/10)
        key = lot if cap==c.TICKET else lot+(cap,)
        was_known = key in self.days.cache
        stock = key in self.previous
        shared = key in self.origins
        repeated = key in self.seen
        assert was_known == (stock or shared or repeated)
        status, used = "missing","withheld"
        try:
            status, record, used = self.days.lookup(info,cash,market)
            assert (used=="computed") == (not was_known)
            assert (status,record) == self.days.cache[key][:2]
            if shared:
                self.origins_used[self.origins[key]] += 1
            self.seen.add(key)
            return status,record,used
        except c.Absent as error:
            if error.debit:
                status = "unresolved"
            raise
        finally:
            self.log.append(dict(**info,cap=cap,status=status,used=used,
                                 stock_prior=int(stock),shared_prior=int(shared),
                                 shared_origin=self.origins.get(key,""),
                                 calculated=int(used=="computed"),repeated=int(repeated)))


def verify_account_prices(c, audit):
    fields = ("feed","micro","decision","symbol","cap")
    def identity(r):
        return tuple(r[k] for k in fields)
    produced = {identity(r):r for r in audit.days.new}
    assert len(produced)==len(audit.days.new)
    lookups = [r for r in audit.log if r["calculated"] or r["used"]=="withheld"]
    assert len(lookups)==len(produced)
    for r in lookups:
        key = identity(r)
        assert not (r["stock_prior"] or r["shared_prior"] or r["repeated"])
        assert produced[key]["status"]==r["status"]
    assert Counter(r["used"] for r in audit.log)==audit.days.uses
    assert all(r["cap"] <= c.TICKET for r in audit.log)


def local_prices(c,rules,feed):
    if feed=="kucoin":
        book, verified_rules, _, _ = c.module["inputs"]()
        assert verified_rules==rules
    else:
        assert feed=="binance"
        book = c.alternative()
    assert all(all(t in book[s] for t in range(c.L-168*c.H,c.U,c.H)) for s in c.v.TICKERS)
    return book
