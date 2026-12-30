"""In-memory adversarial cases only."""
from pathlib import Path
from decimal import Decimal as D
import sys,unittest,copy
sys.path.insert(0,str(Path(__file__).resolve().parent))
import run
p=run.method
prices=run.prices

def row(cycle=1,at=1000,cash=620000,units=100,back=618000,cost='3000',scale=6,**changes):
    d=dict(approved=cycle==1,at=at,cycle=cycle,pool=('A',),clean=True,quote_kind='bound',proposed=cash,
        lot=dict(buy=D(str(at))-2,sale=D(str(at))-1,entry=cash,units=units,proceeds=back,
                 cost=D(cost),scale=scale,par=False,price=D(1)),
        observed=dict(observed_at=at-1,price=1 if cycle==1 else 1.007))
    d.update(changes)
    return d
def trial(b=None,a=None,extra=None):
    a=a or row()
    return p.evaluate(prices,[a,*(extra or []),b or row(2,1900,back=626001)],a,900,1800)
class Study(unittest.TestCase):
    def test_exact(self):
        out=trial()
        self.assertEqual((out['chart'],out['quantity'],out['decimals']),('p07','same','both'))
        self.assertEqual(out['none'],dict(input='screen',cash='over',eligible='over',exact='over',gain='over'))
        self.assertEqual(out['both']['gain'],'unmatched')
        self.assertEqual(out['target']['gain'],'low')
        self.assertEqual((out['chart_time'],out['sale_time']),('outside','outside'))
    def test_fixed_initial(self):
        for v in (row(2,1900,quote_kind='unbound'),row(2,1900,quote_kind='conflict')):
            self.assertEqual(trial(row(3,1940),extra=[v])['quantity'],'later_quote')
        self.assertEqual(trial(row(2,1900),extra=[row(3,1900)])['match'],'tied_later')
        self.assertEqual(trial(extra=[row(2,1000)])['match'],'tied_anchor')
    def test_cycling(self):
        self.assertEqual(trial(row(1,2050))['match'],'cycle')
        self.assertEqual(trial(row(2,2050,clean=False))['match'],'later_history')
        self.assertEqual(trial(a=row(clean=False))['match'],'anchor_history')
        self.assertEqual(trial(a=row(quote_kind='unsupported'))['quantity'],'anchor_quote')
    def test_bounds(self):
        for seconds,value in ((899.999,'absent'),(900,'paired'),(1800,'paired'),(1800.001,'absent')):
            self.assertEqual(trial(row(2,seconds+1000))['match'],value)
        for delay,answer in ((-1,'age'),(0,'p07'),(90,'p07'),(90.001,'age')):
            b=row(2,2010);b['observed']['observed_at']-=delay-1
            self.assertEqual(trial(b)['chart'],answer)
        for x in (0,True,float('inf'),float('nan')):
            self.assertEqual(trial(row(2,1900,observed=dict(price=x,observed_at=1899)))['chart'],'invalid')
    def test_full_cost(self):
        for cash,word in ((626000,'low'),(626001,'over')):
            self.assertEqual(trial(row(2,1900,back=cash))['none']['cash'],word)
        for setup,back in [('target',672041),('both',717309)]:
            self.assertEqual(trial(row(2,1900,back=back))[setup]['cash'],'low')
            self.assertEqual(trial(row(2,1900,back=back+1))[setup]['cash'],'over')
        self.assertEqual(trial(row(2,1900,back=626001,cost='3001'))['none']['gain'],'low')
        self.assertEqual(trial(a=row(cash=817000,cost='3001'))['none']['input'],'different')
    def test_foreign_scale_and_residual(self):
        for units,tag in ((99,'partial'),(101,'more')):
            q=trial(row(2,1900,units=units,back=821352))
            self.assertEqual((q['quantity'],q['none']['gain']),(tag,'unmatched'))
            self.assertEqual(q['none']['cash'],'over'if units==99 else'unavailable')
        self.assertEqual(trial(row(2,1900,scale=7))['quantity'],'scale')
        self.assertEqual(trial(row(2,1900,back=700000,scale=None))['none']['gain'],'unmatched')
    def test_ordering(self):
        b=row(2,1900);b['lot']['buy']=D(1000)
        self.assertEqual(trial(b)['quantity'],'unordered')
    def test_cost_edges(self):
        self.assertEqual(trial(a=row(cash=820000))['none']['input'],'different')
        self.assertEqual(trial(a=row(cash=820001))['none']['input'],'outside')
        self.assertEqual(trial(a=row(cash=725690,cost='3001'))['both']['input'],'cost')
        for back,word in [(678172,'stop'),(678173,'screen')]:
            t=row(cash=700000,cost='3010.5',back=back)
            self.assertEqual(trial(a=t)['both']['input'],word)
        self.assertEqual(trial(a=row(cash=700070,cost='3994.5',back=700000))['both']['input'],'ceiling')
        self.assertEqual(trial(a=row(cash=700070,cost='3994.49',back=700000))['both']['input'],'screen')
    def test_isolation(self):
        rows=[row(i+1,1000+i*60,approved=True)for i in range(10)]+[row(11,2440,approved=False),row(12,3000,approved=True)]
        x=p.summary(prices,{('A',):rows},1000,3000,{})
        run.validate(x)
        self.assertEqual((x['entries'],x['retained'],x['approvals'],x['pools']),(11,12,10,1))
        self.assertEqual((x['quarter']['endpoints'],x['quarter']['distinct'],x['quarter']['largest']),(1,1,10))
        self.assertEqual(x['later']['all']['match'],dict(absent=10))
        z=p.plus(x,x);run.validate(z)
        self.assertEqual((z['quarter']['largest'],z['quarter']['endpoints'],z['pools']),(10,2,2))
        z['quarter']['largest']=1
        with self.assertRaises(ValueError):run.validate(z)
        d=copy.deepcopy(x)
        d['quarter']['all']['both']['gain']['unmatched']=47
        with self.assertRaises(ValueError):run.validate(d)
    def test_zero_trials(self):
        run.validate(p.summary(prices,{},1000,3000,{}))
        run.validate(p.summary(prices,{('A',):[row(approved=False)]},1000,3000,{}))
    def test_separation(self):
        self.assertEqual(run.WINDOWS[0][0],1798417800)
        self.assertEqual(run.WINDOWS[-1][1],1798493400)
        for prev,cur in zip(run.WINDOWS,run.WINDOWS[1:]):self.assertEqual(prev[1],cur[0])
        run.base.verify(run.PARENT)
if __name__=='__main__':unittest.main()
