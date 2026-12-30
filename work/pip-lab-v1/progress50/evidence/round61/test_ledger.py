"""Check the global time index, alias definitions, denominator and tamper rejection."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest

D=Path(__file__).resolve().parent
I=run_path(str(D/'inputs.py'))
L=run_path(str(D/'ledger.py'))

class Ledger(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows=I['load']()
        cls.index=L['trace'](*cls.rows)

    def test_all_settlements_and_slot_links(self):
        raw,reviews,*_=self.rows
        self.assertEqual(sorted(r['sale_i'] for r in self.index),list(range(len(raw))))
        self.assertEqual(len({r['review_i'] for r in self.index}),len(raw))
        self.assertEqual([x['decision'] for x in self.index],sorted(x['decision'] for x in raw))
        for i,row in enumerate(self.index):
            self.assertEqual(row['ledger_i'],i)
            self.assertEqual({k:row[k] for k in raw[0]},raw[row['sale_i']])
            review=reviews[row['review_i']]
            self.assertEqual(review['status'],'bought')
            self.assertEqual(L['case'](review),L['case'](row))
            self.assertEqual(review['decision'],row['decision'])
            for name,cols in L['CLOCK_FIELDS'].items():
                first=self.index[row['first_'+name]]
                self.assertLessEqual(first['ledger_i'],i)
                self.assertEqual(L['key'](row,cols),L['key'](first,cols))

    def test_distinct_cases_not_stackable(self):
        restart=[x for x in self.index if x['window']=='restart']
        self.assertEqual(len(restart),60)
        for x in restart:
            full=self.rows[0][x['matching_full_sale_i']]
            self.assertEqual(full['window'],'full')
            self.assertNotEqual(x['settled'],full['settled'])
            self.assertEqual(L['key'](x,L['CLOCK_FIELDS']['flow']),L['key'](full,L['CLOCK_FIELDS']['flow']))

    def test_trade_identity_counterexamples(self):
        exc=L['exceptions'](self.index)
        self.assertEqual(len(exc['same_clock_different_choice']),2)
        self.assertEqual(len(exc['same_choice_different_path']),1)
        self.assertEqual(len(exc['matching_flows_across_feeds']),2)
        a=self.index[0]
        for field,kept,broken in [('symbol','interval','choice'),('units','path','purchased'),
                                  ('net','priced','flow'),('exit','choice','path')]:
            b=dict(a)
            b[field]={'symbol':'TEST','units':'1.01','net':'1','exit':'1900-01-01T00:00Z'}[field]
            self.assertEqual(L['key'](a,L['CLOCK_FIELDS'][kept]),L['key'](b,L['CLOCK_FIELDS'][kept]))
            self.assertNotEqual(L['key'](a,L['CLOCK_FIELDS'][broken]),L['key'](b,L['CLOCK_FIELDS'][broken]))

    def test_no_numeric_rounding_or_float_collapse(self):
        exact=lambda s:L['key']({'units':s},'units')
        self.assertEqual(exact('0.1'),exact('0.100'))
        self.assertNotEqual(exact('0.10000000000000000001'),exact('0.1'))

    def test_corruption_stops_publication(self):
        raw,reviews,counts,agreement=self.rows
        for target,field,bad in [(0,'entry',raw[0]['decision']),(0,'exit',raw[0]['entry']),
                                 (1,'decision',raw[0]['decision']),(-1,'net','1.3'),
                                 (-1,'reason','stop'),(-1,'units','NaN')]:
            rows=deepcopy(raw)
            rows[target][field]=bad
            with self.subTest(field=field),self.assertRaises(ValueError):
                L['trace'](rows,reviews,counts,agreement)
        with self.assertRaises(ValueError):
            L['trace'](raw,reviews,counts,dict(agreement,unresolved=1))

if __name__=='__main__':
    unittest.main()
