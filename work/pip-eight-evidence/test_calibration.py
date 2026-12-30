import unittest,calibration as ca
from native import S,D,T
class Scores(unittest.TestCase):
    def test_green(self):
        c=ca.summarize_one((1.,0.,0.),1.,.89,1.,1.3,('target',.92))
        self.assertAlmostEqual(c['brier'],0);self.assertEqual(c['green'],0)
        self.assertEqual(c['coverage'],1);self.assertAlmostEqual(c['mae'],.08)
    def test_steps(self):
        self.assertEqual(ca.summarize_one((1.,0.,0.),1.,.8,1.,1.2,('stop',1.1))['brier'],2)
        self.assertEqual(ca.summarize_one((.5,.5,0.),.5,.8,1.,1.2,('time',1.3))['coverage'],0)
        with self.assertRaises(ValueError):ca.summarize_one((1.,1.,1.),1.,.8,1.,1.2,('time',1.))
    def test_window(self):
        q={t:(10.,11.,9.,10.1,500.)for t in range(0,T,S)}
        self.assertEqual(ca.result(q,0),('time',1.01))
        q[S]=(10.,15.,6.,9.,501.)
        self.assertEqual(ca.result(q,0),('stop',1.01))
        del q[2*S]
        self.assertIsNone(ca.result(q,0))
    def test_pair_control(self):
        x=[0.]*52;x[5]=None
        self.assertEqual(ca.paired(x,100),[0.,0.])
        x[9]=.5
        self.assertEqual(ca.paired(x,200),ca.paired(x,200))
        self.assertGreater(ca.paired(x,200)[1],0)
if __name__=='__main__':unittest.main()

