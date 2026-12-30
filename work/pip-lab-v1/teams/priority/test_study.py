"""Adversarial checks for the locked comparison, Python 3.12 standard library."""
import json
import unittest
import audit
import study as s


def row(mint, t, cycle, prior='yes', outcome='no', venue='raydium', quote='USDC'):
    return dict(mint=mint,key=(mint,'pool',venue,quote),t=t,cycle=cycle,
                half='A' if t < s.SPLIT else 'B',prior=prior,route=outcome,
                venue=venue,quote=quote,risk=False,approval=False)


class StudyChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = s.sources()
        cls.rows,cls.tail = s.samples(cls.src[s.PRICE])
        cls.result = s.run()

    def test_saved_receipts(self):
        self.assertEqual(self.result,json.loads(s.OUT.read_bytes()))
        self.assertEqual(audit.build(),json.loads(audit.OUT.read_bytes()))

    def test_bad_digest(self):
        with self.assertRaises(ValueError):
            s.verified(s.HERE/'Plan.md','f'*64)

    def test_prefix_only(self):
        end = [x for x in self.rows if x['half']=='B'][0]['t']
        prefix = [x for x in self.rows if x['t']<end]
        for k in s.BANDS:
            self.assertEqual(s.analyze(prefix,k)['A'],self.result['arms'][k]['A'])

    def test_no_future_columns(self):
        import csv
        import io
        content = io.StringIO()
        source = csv.DictReader(io.StringIO(self.src[s.PRICE].decode('utf-8-sig')))
        dst = csv.DictWriter(content,fieldnames=source.fieldnames)
        dst.writeheader()
        for r in source:
            if (r['study'],r['reference_only'],r['minutes'],r['group'])==('Later','yes','15','all'):
                for k in ('later_price_utc','move','close','follow','state','elapsed','green'):
                    r[k]='unavailable'
                dst.writerow(r)
        self.assertEqual(s.samples(content.getvalue().encode())[0],self.rows)

    def test_cutoff_and_coverage(self):
        self.assertEqual((len(self.rows),self.tail),(241,3))
        self.assertTrue(all(s.START<=r['t']<s.END for r in self.rows))
        self.assertEqual(len({r['mint'] for r in self.rows}),77)
        self.assertEqual(len({r['cycle'] for r in self.rows}),187)

    def test_staleness_and_no_history(self):
        prev = row('a',s.START,1,outcome='yes')
        self.assertEqual(s.history(None,prev),'unknown')
        self.assertEqual(s.history(prev,row('a',s.START+3600,2)),'yes')
        self.assertEqual(s.history(prev,row('a',s.START+3601,2)),'unknown')

    def test_wrong_identity_and_ties(self):
        prev = row('a',s.START,1)
        for now in (row('b',s.START+20,2),row('a',s.START+20,2,quote='wSOL'),
                    row('a',s.START,2),row('a',s.START+10,1)):
            with self.assertRaises(ValueError):
                s.history(prev,now)

    def test_pair_ordering_and_no_cherry_pick(self):
        rows = [row('d',s.START,1,'yes','yes'),row('a',s.START,1),row('b',s.START,1,'no','yes')]
        draws = s.paired(rows,'prior')['same_scan']
        self.assertEqual(s.tally(draws)['losses'],1)
        self.assertEqual(s.paired(rows[::-1],'prior')['same_scan'],draws)

    def test_spacing_global_no_replacement(self):
        data = []
        for i,(a,b,t) in enumerate((('a','b',s.START),('b','c',s.SPLIT),
                                    ('d','e',s.SPLIT+30),('d','e',s.SPLIT+900))):
            data.extend((row(a,t,i),row(b,t,i,'no')))
        p = s.paired(data,'prior')
        self.assertEqual([len(v) for v in p.values()],[4,3,2])
        self.assertEqual([a['cycle'] for a,b in p['distinct']],[0,3])

    def test_unknown_history_excluded_from_primary(self):
        data = [row('a',s.START,1,'unknown','yes'),row('b',s.START,1,'no','no')]
        self.assertFalse(s.paired(data,'prior')['same_scan'])
        self.assertEqual(s.analyze(data,'prior')['A']['unknown']['tagged'],1)

    def test_missing_is_inconclusive(self):
        self.assertEqual(s.decision(s.analyze([],'prior')),'insufficient coverage')
        self.assertEqual(self.result['prior_result'],'insufficient coverage')

    def test_competition_bounds(self):
        data = [row('a',s.START,1,'yes','yes'),row('b',s.START,1,'yes','no')]
        self.assertEqual(audit.competition(data)['A']['tag_only_identical_alternative'],1)
        data[1]['prior']='no'
        self.assertEqual(audit.competition(data)['A']['tag_and_alternative_features'],1)
        self.assertTrue(all(v['tag_and_alternative_features']==0
                            for v in audit.competition(self.rows).values()))

    def test_positive_and_negative_controls(self):
        data=[]
        for h,offset in enumerate((s.START,s.SPLIT)):
            for j in range(5):
                data.extend([row(str((h,j,'a')),offset+900*j,5*h+j,'yes','yes'),
                             row(str((h,j,'b')),offset+900*j,5*h+j,'no')])
        self.assertEqual(s.decision(s.analyze(data,'prior')),'supported tag only')
        for r in data:
            r['route']='no'
        self.assertEqual(s.decision(s.analyze(data,'prior')),'contradicted')

    def test_cost_failures(self):
        for g in self.result['separate_cost_study'].values():
            for d in g.values():
                self.assertEqual(d['complete'],d['reasons']['full_impact']+d['reasons']['cost'])
                self.assertEqual(d['after_impact']-d['reasons']['cost'],d['after_cost'])
                self.assertEqual(d['after_cost'],0)

    def test_cross_block_mismatch(self):
        b = json.loads(self.src[s.ROUTES])
        j = json.loads(self.src[s.JOINT])
        with self.assertRaises(ValueError):
            s.secondary(b[::-1],j)
        j['cohorts']['aligned']['sources']['cost']+=1
        with self.assertRaises(ValueError):
            s.secondary(b,j)

    def test_unknown_reason_refused(self):
        with self.assertRaises(ValueError):
            s.reasons({'impact_entry':1,'untested':1},2)


if __name__=='__main__':
    unittest.main()
