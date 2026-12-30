import unittest
import quote_checks as q
class Tests(unittest.TestCase):
    def test_boundaries(self):
        self.assertEqual(q.label('stale','stale',1.03,True),'unusable')
        self.assertEqual(q.label('','over',1.00001,True),'impact')
        self.assertEqual(q.label('','too expensive',1,True),'cost')
        self.assertEqual(q.label('','other fault',.1,False),'unusable')
        self.assertEqual(q.label('','',1,False),'ok')
    def test_receipts(self):
        x=dict(cycle=1,hash='a',raw=500000,rent=767350,lead=True,result='ok')
        y=dict(x,hash='b',cycle=2,lead=False,raw=750000)
        rows=[dict(v,status='verified')for v in (x,y)]
        b=q.summarize([x,y],rows)
        self.assertEqual([b['all'][k]for k in ('total','ok','keep')],[2,2,1])
        self.assertEqual(b['leads']['total'],1)
        for group in ([x],[y,x],[dict(x,result='unknown'),y]):
            with self.assertRaises((RuntimeError,ValueError,AssertionError)):q.summarize(group,rows)
if __name__=='__main__':unittest.main()

