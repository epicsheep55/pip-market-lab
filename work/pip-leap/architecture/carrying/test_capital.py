"""Synthetic boundary and accounting checks. No exchange prices are read."""
import unittest
from decimal import Decimal as Dec
from bars import *
from clockstudy import actual,study
def H(o=100,l=None,c=None,delay=0):
    return Hour(o,c or o,(0,)*delay+((l or o),)*(12-delay),delay)
def setup(v=100,end=100):
    return {c:{d+HOUR*(j+1):H(v if j<72 else end)for d in STARTS[:3]for j in range(73)}for c in COINS}
def intent(i,asset='JUP'):
    return {**dict.fromkeys(PLANS,asset),'at':STARTS[i],'state':'priced'}
class Model(unittest.TestCase):
    def test_dates(self):
        self.assertEqual(len(STARTS),167)
        self.assertEqual(STARTS[-1]+DAY*4,END)
        self.assertEqual(STARTS[84],when(2026,1,3))
    def test_split(self):
        self.assertEqual(SEED_BAL,828000000000)
        self.assertEqual(allocation(CASH,GAS),724451)
        self.assertLessEqual(724451*U+(2*HOLD+50000)*L,820000*U)
        self.assertGreater(724452*U+(2*HOLD+50000)*L,820000*U)
        self.assertIsNone(allocation(400000,GAS))
        self.assertIsNone(allocation(5000000,100000))
    def test_deposit(self):
        self.assertEqual(gate(620000,GAS,2,50000),'stop_margin')
        self.assertEqual(gate(620000,GAS,1,50000),'ready')
        self.assertEqual(gate(420000,GAS,2,5000),'stop_margin')
        self.assertEqual(gate(724451,GAS,2,50000),'ready')
    def test_reserve(self):
        for n in range(3):
            for f in FEES:
                exact=1150000+n*HOLD+f
                self.assertEqual(gate(724451,exact-1,n,f),'reserve')
                self.assertEqual(gate(724451,exact,n,f),'ready')
    def test_floor(self):
        for p in (420000,620000,724451):
            for a,b in [(100,102),(7,9),(123456788,222222222),(901,3)]:
                for stress in (False,True):
                    x=Dec(p)*b*Dec('.9680325452380952')/a
                    expected=int(x*(Dec('.99')if stress else 1))
                    self.assertEqual(proceeds(p,b,a,stress),expected)
    def test_unseen_prices(self):
        a=STARTS[0];map0={}
        for c,q in zip(COINS,(115,110,130),strict=True):
            map0[c]={a-HOUR:H(q),a-HOUR-DAY:H(117),a-HOUR-28*DAY:H(100)}
        choice=decision(a,map0)
        self.assertEqual([choice[k]for k in PLANS],['JUP','PYTH','RAY','RAY'])
        for hour in (a,a+HOUR,a+48*HOUR):map0['RAY'][hour]=H(40000)
        self.assertEqual(decision(a,map0),choice)
        map0['RAY'][a-HOUR]=None
        self.assertEqual(decision(a,map0)['state'],'unavailable')
    def test_strict(self):
        at=STARTS[0]
        def price(x,y,z):
            return {at-HOUR:H(x),at-HOUR-DAY:H(y),at-HOUR-28*DAY:H(z)}
        tape=dict.fromkeys(COINS,price(100,111,100))
        self.assertIsNone(decision(at,tape)['trend'])
        tape=dict.fromkeys(COINS,price(100,100,99))
        self.assertIsNone(decision(at,tape)['pullback'])
        self.assertEqual(decision(at,tape)['trend'],'JUP')
        tape=dict.fromkeys(COINS,price(101,103,98))
        self.assertEqual(decision(at,tape)['pullback'],'JUP')
    def test_holds_once(self):
        books=setup(end=111)
        choices=[intent(0),intent(1,'RAY'),intent(2)]
        for style,want in [('bridge',[2,1,0]),('direct',[1,1,0]),('reuse',[0,0,0])]:
            tape=replay(choices,books,'USDT','pullback',style,50000,False)
            raw=tape['events'];s=tape['summary']
            self.assertEqual([len(v['created'])for v in raw],want)
            self.assertTrue(all(r['reason']=='timer'for r in raw))
            self.assertEqual(s['sol'],GAS-6*50000-HOLD*sum(want))
            self.assertEqual(s['fees'],6*50000*L)
            self.assertEqual(s['trading']-s['gain'],s['hold'])
            self.assertEqual(s['available'],s['sol']*L+s['cash']*U)
            self.assertEqual(s['gain'],sum(r['net']for r in raw))
            self.assertEqual(s['without_best'],s['gain']-max(r['net']for r in raw))
    def test_stop_cost(self):
        books=setup(v=100,end=120)
        books['JUP'][START+HOUR]=H(100,97)
        for style,result in [('bridge','stop'),('direct','timer'),('reuse','timer')]:
            plan=replay([intent(0)],books,'USDT','pullback',style,50000,False)
            self.assertEqual(plan['events'][0]['reason'],result)
    def test_first_trigger(self):
        books=setup(end=150)
        books['JUP'][START+HOUR]=Hour(100,99,(95,55,11)+(99,)*9)
        book=Book()
        r=book.one(0,intent(0),'pullback','direct',50000,True,books)
        self.assertEqual(r['closing'],55)
        self.assertEqual(r['sold'],START+HOUR+300)
        self.assertEqual(r['received'],proceeds(724451,55,100,True))
    def test_absent_signal(self):
        row=intent(0,None);row['state']='unavailable'
        x=Book().one(0,row,'pullback','direct',50000,True,{})
        self.assertEqual(x['reason'],'missing_signal')
        self.assertEqual(x['equity'],SEED_BAL)
    def test_absent_entry(self):
        tape=setup()
        tape['JUP'][START+HOUR]=None
        x=replay([intent(0),intent(1)],tape,'USDC','pullback','direct',50000,False)
        self.assertEqual(x['summary']['n'],1)
        self.assertEqual(x['events'][0]['reason'],'missing_entry')
        self.assertEqual(x['events'][1]['created'],['JUP'])
    def test_absent_exit(self):
        for j in (2,72,73):
            tape=setup()
            del tape['JUP'][START+j*HOUR]
            plan=replay([intent(0),intent(1)],tape,'USDC','pullback','bridge',50000,False)
            self.assertEqual(len(plan['events']),1)
            self.assertEqual(plan['events'][0]['reason'],'unresolved')
            self.assertIsNone(plan['summary']['gain'])
            self.assertEqual(plan['summary']['fees'],50000*L)
            self.assertEqual(plan['summary']['hold'],2*HOLD*L)
    def test_identical_control_fails(self):
        tape=setup(end=120)
        choices=[intent(i)for i in range(3)]
        allpaths=cases(choices,tape,'USDT')+cases(choices,tape,'USDC')
        self.assertFalse(compare(allpaths)['passed'])
        self.assertFalse(compare(allpaths)['tests']['alternatives'])
        self.assertRaises(ValueError,compare,allpaths+[allpaths[0]])
    def test_complete_controls_on_same_clocks(self):
        tape=setup(end=110)
        moves=[intent(i)if i<3 else intent(i,None)for i in range(len(STARTS))]
        a=cases(moves,tape,'USDT')+cases(moves,tape,'USDC')
        self.assertTrue(compare(a)['tests']['full'])
        self.assertFalse(compare(a)['tests']['alternatives'])
        self.assertEqual(a[0]['summary']['halves'][1]['net'],0)
        self.assertEqual(a[0]['summary']['halves'][0]['n'],3)
        self.assertEqual(a[0]['summary']['counts']['idle'],164)
    def test_trade_hour(self):
        raw=(100,120,92,111)
        self.assertEqual(make_hour([None]*3+[raw]*9),Hour(100,111,(0,0,0)+(92,)*9,3))
        self.assertIsNone(make_hour([None]*12))
        self.assertRaises(ValueError,make_hour,[None]*11)
    def test_ohlc(self):
        r=['0','1','1.2','0.9','1.1','3','299999999','3','5','0','0','0']
        self.assertEqual(bar(r,0),(100000000,120000000,90000000,110000000))
        r[8]='0'
        self.assertRaises(ValueError,bar,r,0)
        r[5]=r[7]='0'
        self.assertIsNone(bar(r,0))
        for k,bad in [(0,'1'),(3,'2'),(1,'0'),(6,'300000000'),(2,'0.000000001')]:
            altered=r.copy();altered[k]=bad
            self.assertRaises(ValueError,bar,altered,0)
    def test_clock_path(self):
        self.assertFalse(study([])['available'])
        days=[]
        for i in range(4):
            bars=[(100,101,99,100)]*78
            bars[3]=[(100,115,85,101),(100,115,97,100),(100,102,95,99),(100,101,95,100)][i]
            bars[74]=(103,110,99,105)
            days.append((i,bars))
        evidence=actual(days,724451)
        self.assertEqual([evidence[k]for k in ('target','stop','neither','green')],[1,1,2,3])
        self.assertEqual(evidence['after']['bridge']['above'],0)
        self.assertEqual(evidence['after']['reuse']['above'],3)
if __name__=='__main__':unittest.main()
