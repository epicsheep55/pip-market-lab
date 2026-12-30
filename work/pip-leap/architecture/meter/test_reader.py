from publish import sample,html,kit
from verify import check,read,dump,summary
import unittest,io,zipfile

class TestRecovery(unittest.TestCase):
    def setUp(self):
        self.f=sample()
    def bad(self,**patch):
        k='after-6.json'
        self.f[k]=dump(dict(read(self.f[k]),**patch))
        with self.assertRaises(ValueError):check(self.f)
    def group(self,key='pool',**patch):
        self.bad(**{key:dict(read(self.f['after-6.json'])[key],**patch)})
    def test_statuses(self):
        data=check(self.f)
        self.assertEqual([r['state']for r in data['rows']],['unseen','complete','partial'])
        self.assertEqual(data['rows'][-1]['pool']['fields'],4)
        self.assertEqual(summary(dict(n=1,reported=0,fields=0)),'missing')
        self.assertEqual(summary(dict(n=1,reported=1,fields=0)),'incomplete')
    def test_counts_outside_pool(self):
        self.group('whole',price_pair=896,full=896)
    def test_no_extra_pairs_in_remainder(self):
        k='after-6.json'
        x=read(self.f[k])
        x['pool']['full']=1
        x['whole']['price_pair']=x['whole']['full']
        self.f[k]=dump(x)
        with self.assertRaises(ValueError):check(self.f)
    def test_no_negative_net_increase(self):
        self.group('whole',missing=6,reported=894,fresh=893,incomplete_fresh=5)
    def test_cumulative(self):
        self.group(rug_yes=1,both_risks=2,macro_yes=2)
    def test_no_float(self):
        self.group(n=6.0)
    def test_no_boolean(self):
        self.group(reported=True)
    def test_no_unknown_field(self):
        self.group(address=1)
    def test_no_split_pools(self):
        self.group(tokens=2)
    def test_no_votes_inferred(self):
        self.group(both_risks=4)
    def test_no_price_without_both(self):
        self.group(price_pair=1)
    def test_report_partition(self):
        self.group(missing=0)
    def test_fresh_partition(self):
        self.group(present_but_old=1)
    def test_fields_partition(self):
        self.group(incomplete_fresh=0)
    def test_no_overlap_excess(self):
        self.group(blocked=0)
    def test_previous(self):
        self.bad(previous={})
    def test_no_gap_mask(self):
        self.bad(complete=True)
    def test_no_alternate_build(self):
        self.f['Install.json']=dump(dict(read(self.f['Install.json']),target='x'))
        with self.assertRaises(ValueError):check(self.f)
    def test_gap_preserved(self):
        self.f.pop('after-3.json')
        self.f['after-6.json']=dump(dict(read(self.f['after-6.json']),previous={'1':read(self.f['after-6.json'])['previous']['1'],'3':None}))
        self.assertEqual([r['h']for r in check(self.f)['rows']],[1,6])
    def test_fixture_never_shipped(self):
        from publish import run
        with self.assertRaises(ValueError):run('publishfixture')
    def test_no_external(self):
        doc=html(check(self.f)).decode()
        self.assertIn("connect-src 'none'",doc)
        self.assertNotIn('__DATA__',doc)
    def test_zip(self):
        with zipfile.ZipFile(io.BytesIO(kit(self.f)))as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(set(z.namelist()),set(self.f)|{'Hashes.json'})
if __name__=='__main__':unittest.main()
