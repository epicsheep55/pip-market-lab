import unittest
import measure as m
r=m.r
def sample(t,yes=None):
    return dict(at=t,cycle=t,pool=('A',),cur=dict(observed_at=t-4),yes=set(r.NAMES if yes is None else yes),market=True,approved=False)
class Check(unittest.TestCase):
    def test_edges(self):
        for j in [300,600]:
            x=m.series(sample(100),[sample(100+j),sample(100+j+j)])
            self.assertEqual((x['strict_chain'],x['actual_pattern'],x['approval']),(1,1,0))
    def test_no_chain(self):
        for j in [299,601]:
            self.assertEqual(m.series(sample(100),[sample(100+j),sample(100+j+j)])['strict_chain'],0)
    def test_early(self):
        x=m.series(sample(100),[sample(280),sample(500),sample(840)])
        self.assertEqual(x['strict_chain'],1)
    def test_alternative(self):
        x=m.series(sample(100),[sample(400),sample(600),sample(1150)])
        self.assertEqual((x['strict_chain'],x['any_chain']),(0,1))
    def test_risk(self):
        x=m.series(sample(100),[sample(400),sample(701,set(r.NAMES)-{'MACRO_CHIEF'})])
        self.assertEqual((x['veto_return'],x['actual_pattern'],x['other_mandatory']),(1,0,0))
    def test_cooldown(self):
        t=m.count([sample(100,[]),sample(200),sample(1299),sample(1300),sample(2800)],4000)
        self.assertEqual((t['focus']['starts'],t['focus']['overlap'],t['others']['starts']),(1,2,1))
    def test_pool(self):
        t=m.series(sample(100),[dict(sample(500),pool=('B',)),sample(820)])
        self.assertEqual((t['reappeared'],t['first_available']),(1,0))
    def test_dupe(self):
        t=m.summarize([sample(100),sample(100)],100,5000)
        self.assertEqual(t['checked'],0)
    def test_first_only(self):
        t=m.series(sample(100),[sample(402),sample(760,set()),sample(815)])
        self.assertEqual(t['actual_pattern'],0)
    def test_elapsed(self):
        t=m.series(sample(100),[sample(700),dict(sample(1301),cur=dict(observed_at=1296))])
        self.assertEqual(t['any_chain'],0)
if __name__=='__main__':unittest.main()
