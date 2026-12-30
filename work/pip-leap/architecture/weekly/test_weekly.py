"""Independent toy panels with predetermined answers."""
import unittest,random,math
from weekly import *
def item(i,pair,repeat,delta):
    return dict(state="complete",index=i,pair=tuple(pair),skips=repeat,half=1 if i<=39 else 2,
        profits={k:delta for k in COSTS})
class TestMethods(unittest.TestCase):
    def test_proceeds(self):
        self.assertEqual(proceeds(2,2,'raw'),0)
        self.assertEqual(proceeds(1,1,'primary'),int(Q(T*499*499,500*500))-T-6129)
        self.assertEqual(proceeds(10,15,'single'),int(T*Q(3,2)*Q(499,500))-T)
        self.assertEqual(proceeds(15,10,'stress'),int(T*Q(2,3)*Q(199,200)**2)-T-6129)
    def test_constant_ranks(self):
        panel={k:[dict.fromkeys(('open0','open1','before'),'1') for _ in range(78)]for k in 'ABCDEF'}
        scope=winners(panel)
        self.assertTrue(all(s['pair']==('A','D')and all(s['skips'])for s in scope))
        self.assertEqual(len(scope),74)
        self.assertEqual(sum(s['half']==2 for s in scope),37)
        x=evaluate(scope,'primary')
        self.assertGreater(x['effect'],0)
        self.assertEqual(x['remaining'],0)
        self.assertEqual(x['excess'],0)
        panel['B'][4]['before']=None
        self.assertEqual([r['index']for r in winners(panel)if r['state']=='incomplete_ranking'],[4,5,6])
        panel['A'][15]['open1']=None
        self.assertEqual([r['index']for r in winners(panel)if r['state']=='missing_price'],[14,15])
    def test_conditional(self):
        g=[item(10,'AD',[True,False],(-10,10)),item(41,'AD',[False,True],(10,-10))]
        v=evaluate(g,'raw')
        self.assertEqual(v['effect'],5)
        self.assertEqual(v['expected'],0)
        self.assertEqual(v['controls']['pair']['residual'],5)
        self.assertEqual(v['controls']['pair']['variance'],25)
        self.assertEqual(v['controls']['block']['residual'],0)
    def test_identity(self):
        r=random.Random(315)
        for j in range(120):
            population=[]
            for i in range(3,11):
                p=(r.choice('ABC'),r.choice('DEF'));skip=(r.randint(0,1),r.randint(0,1))
                values=(r.randint(-100,100),r.randint(-100,100))
                population.append(item(i,p,skip,values))
            z=evaluate(population,'raw')
            contrast=0
            for u in population:
                a,b=u['profits']['raw'];x,y=u['skips'];contrast+=(b-a)*(x-y)
            self.assertEqual(z['excess'],contrast/(4*len(population)))
            for c in z['controls'].values():
                self.assertAlmostEqual(c['composition']+c['residual'],z['excess'])
    def test_empty(self):
        z=evaluate([], 'raw')
        self.assertEqual(z['n'],0);self.assertIsNone(z['base']);self.assertIsNone(z['controls']['pair']['residual'])
if __name__=='__main__':unittest.main()
