import unittest
from paired import *
def p(t,v=100,s=3,m='m',pool='x',stamp=None,vetted=True):
    return Reading(m,pool,stamp if stamp is not None else t,t,v,s,vetted,True,False,t)
def group(data,group='both',scope='all'):
    return process(data,0,3600)['followup'][scope][group]
class Test(unittest.TestCase):
    def test_before_and_after(self):
        self.assertEqual(group([p(10),p(909),p(1091)])['covered'],0)
        for t in (910,1090):
            self.assertEqual(group([p(10),p(t,108)])['over_hurdle'],1)
        self.assertEqual(group([p(10),p(1090,108,stamp=909)])['covered'],0)
        self.assertEqual(group([p(10),p(1091,108,stamp=1090)])['covered'],0)
    def test_spacing(self):
        a=process([p(1),p(1200),p(1201),p(1202),p(2401),p(2521)],0,3600)
        self.assertEqual(a['followup']['all']['both']['sample'],3)
        self.assertEqual(a['spacing']['too_late'],1)
        self.assertEqual(a['spacing']['too_close'],2)
    def test_earliest_and_matching_pair(self):
        root=p(10)
        seq=[root,p(1030,350),p(950,72),p(939,170,pool='y'),p(921,485,m='m2')]
        self.assertAlmostEqual(group(seq)['median'],-.28)
        self.assertEqual(group(seq)['missing'],1)
        self.assertEqual(group(seq)['upper'],.5)
        self.assertEqual(group(seq)['lower'],0)
    def test_conflicting_time(self):
        a=[p(10),p(950,108),p(952,109,stamp=950),p(980,113)]
        self.assertEqual(group(a)['covered'],0)
        self.assertEqual(group([p(10),p(12,105,stamp=10),p(950,108)])['covered'],0)
    def test_vetoed_and_threshold(self):
        self.assertTrue(.041<HURDLE<.043)
        data=[p(10,100,vetted=False),p(950,104),p(1600,100),p(2500,105)]
        self.assertEqual(group(data)['covered'],2)
        self.assertEqual(group(data,scope='risk_clear')['covered'],1)
        self.assertEqual(group(data)['over_hurdle'],1)
        self.assertEqual(group(data)['rising'],2)
    def test_groups_do_not_mix(self):
        for s in range(4):
            for i in range(4):
                self.assertEqual(group([p(10,s=s),p(950,s=i)],LABELS[i])['sample'],int(i==s))
    def test_blank_input(self):
        self.assertIsNone(group([])['median'])
        self.assertEqual(group([])['covered'],0)
if __name__=='__main__':unittest.main()
