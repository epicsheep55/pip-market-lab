"""PIP-224 synthetic checks, no external access."""
import sys, random, unittest
from pathlib import Path
from datetime import date, timedelta
from decimal import Decimal as D
from fractions import Fraction as Q
from dataclasses import replace
sys.path.insert(0, str(Path(__file__).resolve().parent))
from annual_signal import Annual,Filing,Close,month_screen

prev = Annual(2024, 100, 20, 21, 42, 15, 11, 10)
now = Annual(2025, 110, 22, 26, 49, 19, 10, 10)
doc = Filing("GOOGL", date(2025,12,31), date(2026,2,5), now, prev)
when = date(2026,2,27)
quote = Close("GOOGL", when, D("100"), "RAW_USD",1)
def check(reports=(doc,), day=when, price=quote, **kw):
    settings = dict(session_verified=True, filings_complete=True, actions_complete=True)
    settings.update(kw)
    return month_screen("GOOGL",day,reports,price,**settings)

class TestAnnual(unittest.TestCase):
    def test_equal_margin(self):
        self.assertEqual(check(), "RESEARCH_MATCH")
        self.assertEqual(check(iter([doc])), "RESEARCH_MATCH")
        self.assertEqual(check(price=replace(quote,raw_usd=D("100.01"))),"PRICE_MISS")
        self.assertEqual(doc.boundary(1), D("100.00"))
        self.assertEqual(doc.boundary(10), D("10.00"))
        self.assertEqual(check(price=replace(quote,split_from_report=10,raw_usd=D("10.00"))),"RESEARCH_MATCH")
        self.assertEqual(check(price=replace(quote,split_from_report=10,raw_usd=D("10.01"))),"PRICE_MISS")
    def test_failed_metric(self):
        for data in ({"revenue":100},{"revenue":99},{"operating_income":21},
                     {"diluted_shares":13},{"cfo":18},{"cfo":19}):
            self.assertEqual(check([replace(doc,now=replace(now,**data))]),"BUSINESS_MISS")
        # Exact operating declines cannot be rounded into a flat comparison.
        p = replace(prev,revenue=100000,operating_income=20000)
        n = replace(now,revenue=200000,operating_income=39999)
        self.assertEqual(check([replace(doc, now=n,before=p)]),"BUSINESS_MISS")
    def test_no_coverage(self):
        for k in ("session_verified","filings_complete","actions_complete"):
            self.assertEqual(check(**{k:False}),"UNKNOWN_COVERAGE")
            self.assertEqual(check(**{k:1}),"UNKNOWN_COVERAGE")
        self.assertEqual(check(price=None),"UNKNOWN_PRICE")
        self.assertEqual(check([]),"UNKNOWN_FILING")
        self.assertEqual(check([replace(doc,ticker="NVDA")]),"UNKNOWN_FILING")
        self.assertEqual(check([doc,doc]),"UNKNOWN_DUPLICATE")
    def test_dates(self):
        self.assertEqual(check(day=doc.filed),"UNKNOWN_FILING")
        self.assertEqual(check(day=doc.filed-timedelta(days=1)),"UNKNOWN_FILING")
        self.assertEqual(check(day=doc.filed+timedelta(days=395),price=None),"UNKNOWN_PRICE")
        self.assertEqual(check(day=doc.filed+timedelta(days=396),price=None),"UNKNOWN_STALE")
        delayed=replace(doc, filed=when+timedelta(days=1),now=replace(now,revenue=10))
        self.assertEqual(check([delayed,doc]),"RESEARCH_MATCH")
        revised=Filing("GOOGL", date(2024,12,31), doc.filed+timedelta(days=1),prev,replace(prev,year=2023))
        self.assertEqual(check([doc,revised]),"UNKNOWN_AMENDMENT")
    def test_identifiers(self):
        for args in ({"ticker":"GOOG"},{"basis":"total_return"},{"raw_usd":D("NaN")},{"raw_usd":D("0")},
                     {"raw_usd":D("-1")},{"raw_usd":100.0},{"raw_usd":D("Infinity")},
                     {"split_from_report":None},{"split_from_report":0},{"split_from_report":True}):
            with self.assertRaises(ValueError):replace(quote,**args)
        with self.assertRaises(ValueError):check(price=replace(quote,ticker="NVDA"))
        with self.assertRaises(ValueError):check(price=replace(quote,day=doc.filed))
        with self.assertRaises(ValueError):replace(doc,end=when)
        with self.assertRaises(ValueError):replace(doc,before=doc.now)
    def test_corruption(self):
        for data in ({"revenue":-1},{"diluted_shares":0},{"capex":-100},{"sbc":True},{"year":None},
                     {"net_income":12.34}):
            with self.assertRaises(ValueError):replace(now,**data)
        with self.assertRaises(ValueError):Annual.read({})
    def test_fuzz(self):
        seed=random.Random(224)
        for _ in range(2000):
            def draw(base):
                return replace(base,revenue=seed.randrange(1000,5000),operating_income=seed.randrange(-1000,3000),
                               cfo=seed.randrange(-100,2000),capex=seed.randrange(0,500),
                               diluted_shares=seed.randrange(10,500))
            a,b=draw(now),draw(prev)
            f=replace(doc,now=a,before=b)
            m=seed.choice((1,2,5,10))
            target=Q(a.cfo-a.capex,a.diluted_shares*m)
            gate=all([a.revenue>b.revenue,Q(a.operating_income,a.revenue)>=Q(b.operating_income,b.revenue),
                      target>max(0,Q(b.cfo-b.capex,b.diluted_shares*m))])
            q=Q(3,100)
            cent=max(0,(target*100)//q)
            self.assertEqual(int(f.boundary(m)*100),cent)
            for p in (max(1,cent),cent+1):
                tag=check([f],price=replace(quote,split_from_report=m,raw_usd=D(p)/100))
                result=("RESEARCH_MATCH" if target>=q*Q(p,100) else "PRICE_MISS") if gate else "BUSINESS_MISS"
                self.assertEqual(tag,result)
if __name__=="__main__": unittest.main()
