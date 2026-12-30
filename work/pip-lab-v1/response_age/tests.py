from pathlib import Path
import sys,unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
import calculate as c

class Timing(unittest.TestCase):
    def test_transfer(self):
        self.assertEqual(c.sample(9,0,250,750,450),('later',(9250,9250,10000,10450)))
        self.assertEqual(c.sample(9,0,250,751,0)[0],'at_end')
        self.assertEqual(c.sample(9,0,1000,0,0)[0],'within')
        self.assertEqual(c.sample(10,0,1,0,0)[0],'already_outside')
    def test_age(self):
        self.assertEqual(c.sample(0,10,1,0,0),('at_header',(10000,10001,10001,10001)))
        self.assertEqual(c.sample(10,None,0,0,0),('within',(10000,)*4))
        self.assertEqual(c.sample(8,9,1000,0,0)[1],(9000,10000,10000,10000))
        self.assertEqual(c.sample(0,None,250,99,0),c.sample(0,0,250,99,0))
    def test_duplicates(self):
        date=c.stamp(c.START)
        for key in [[],[date,date],['bad value'],[date.replace('GMT','UTC')],[date.lower()],[None],date,[],[date+' ']]:
            with self.assertRaises(ValueError):c.parse(key,[])
        for age in [[1],[None],['1','2'],[''],['10.0'],['-1'],['+9'],['1'*17],['0 '],[' 4'],['\u0663'],[True],'0']:
            with self.assertRaises(ValueError):c.parse([date],age)
    def test_clock(self):
        t=(0,250,500,700)
        w=tuple(v+c.START for v in t)
        dates=[c.stamp(c.START)]
        for q in [(0,250,499,700),(0,250,300,241),(0,True,2,3),(1,250,500,700),t[:3],list(t),('0',250,500,700)]:
            with self.assertRaises(ValueError):c.corrected(w,q,dates,[])
        with self.assertRaises(ValueError):c.corrected(w,t,[c.stamp(c.START+1000)],[])
        self.assertEqual(c.corrected(w,(7,257,507,707),dates,['000']), (250,250,500,700))
    def test_identical_body(self):
        for z in (0,1,100,249,250,251,450,750):
            low=c.sample(1,0,250,500,z)
            high=c.sample(9,0,250,500,z)
            self.assertEqual(low[0],'within')
            self.assertEqual(high[0],'within'if z<=250 else 'later')
if __name__=='__main__':unittest.main()
