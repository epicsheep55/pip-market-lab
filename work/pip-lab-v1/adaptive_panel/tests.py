"""No history scoring here. Invented values test ordering and isolation."""
import unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import run as m
class Check(unittest.TestCase):
    def setUp(self):
        self.k=('ab','ai_growth','y')
        self.s=dict(zip(self.k,[0,100,100]))
        self.t={'ab':{},'ai_growth':dict(SPY=.8,NVDA=.1),'y':dict(SPY=.9,QQQ=.1)}
    def test_cent(self):
        self.assertEqual([m.ca(x)for x in ['.0049','.005','.015','-.015']],[0,0,2,-2])
        with self.assertRaises(ValueError):m.ca('NaN')
    def test_zero(self):
        self.assertEqual(m.select(self.k,dict.fromkeys(self.k,0)),[])
    def test_tie(self):self.assertEqual(m.select(self.k,self.s),['ai_growth'])
    def test_reorder(self):self.assertEqual(m.select(self.k,dict(reversed(self.s.items()))),['ai_growth'])
    def test_exclude(self):self.assertEqual(m.select(self.k,self.s,True),['y'])
    def test_cash(self):
        x=m.target(self.t,['ai_growth'],2)
        self.assertAlmostEqual(sum(x.values()),.45)
        self.assertEqual(m.target(self.t,[],1),{})
    def test_net(self):
        w=m.target(self.t,['ai_growth','y'],2)
        self.assertAlmostEqual(w['SPY'],.85)
        self.assertAlmostEqual(w['NVDA'],.05)
        self.assertAlmostEqual(w['QQQ'],.05)
    def test_empty_leader(self):
        self.assertEqual(m.target(self.t,m.select(self.k,{**self.s,'ab':300}),1),{})
    def test_bad(self):
        with self.assertRaises(ValueError):m.select(self.k,{'ab':24})
        with self.assertRaises(ValueError):m.target(self.t,['y','y'],2)
        with self.assertRaises(ValueError):m.target({'a':dict(SPY=1.01)},['a'],1)
    def test_time(self):
        dates=[str(i)for i in range(16)]
        rows=[dict(mode='retain',cost='standard',strategy=team,end=dates[j],start=dates[j-11],months=12,net=j*4) for j in range(11,16) for team in self.k]
        old=m.ranks(self.k,dates,rows)
        self.assertEqual(old[0]['ab'],4400)
        rows[-1]['net']=3e7
        self.assertEqual(m.ranks(self.k,dates,rows),old)
        rows[-4]['net']=3e7
        self.assertEqual(m.ranks(self.k,dates,rows)[:-1],old[:-1])
        self.assertNotEqual(m.ranks(self.k,dates,rows)[-1],old[-1])
        with self.assertRaises(ValueError):m.ranks(self.k,dates,rows+rows[:1])
        rows[0]['start']='NA'
        with self.assertRaises(ValueError):m.ranks(self.k,dates,rows)
if __name__=='__main__':unittest.main()
