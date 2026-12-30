import unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_daily import D,read,raw,score
from daily_risk import report,extremes

class RiskTests(unittest.TestCase):
    def test_independent_dollar_and_rate(self):
        seq=[(str(i),'close',D(x)) for i,x in enumerate([40,20,100,60,90,61])]
        x=extremes(seq)
        self.assertEqual(x['max_usd'],40)
        self.assertEqual(x['max_pct'],50)
        self.assertEqual(x['pct_low'],seq[1])
        self.assertEqual(x['usd_low'],seq[3])
    def test_mark_counts(self):
        for func in (lambda n,k:n+100,lambda n,k:500+n%301,lambda n,k:1):
            a=read(raw(v=func))
            q=score(a)
            doc=report(a,q)
            for item in doc['paths']:
                cost,method=item['cost'],item['strategy']
                s=q['summaries'][cost][method]
                first,second=item['with_entry'],item['close_only']
                self.assertEqual(first['marks'],second['marks']+s['all']['purchases'])
                self.assertGreaterEqual(D(first['max_pct']),D(second['max_pct']))
                if method=='cash':
                    self.assertEqual(D(second['max_pct']),0)
    def test_midmonth_fall(self):
        a=read(raw(v=lambda i,k:10 if i==281 else 100))
        q=score(a)
        doc=report(a,q)
        b=next(x for x in doc['paths'] if (x['cost'],x['strategy'])==('standard','passive'))
        self.assertGreater(D(b['close_only']['max_pct']),90)
        self.assertLess(abs(D(q['summaries']['standard']['passive']['all']['drawdown_pct'])),1)

if __name__=='__main__':
    unittest.main()
