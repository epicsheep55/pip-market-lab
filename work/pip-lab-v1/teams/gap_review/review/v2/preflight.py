"""Synthetic cases. No archive input."""
import unittest
import independent as z


def fake(x,i,offset=0,length=z.MS,n=2,price=b'2'):
    t=x.base*1000+i*z.MS+offset
    u=t+length-1
    return t,u,n,[str(t).encode(),price,b'3',b'1',b'2',b'1',str(u).encode(),b'2',str(n).encode(),b'.5',b'1',b'0']


class Controls(unittest.TestCase):
    def setUp(self):
        self.x=z.Market('earlier')
        self.s=self.x.names[0]

    def test_overlap_modes(self):
        x=self.x
        x.fill(self.s,'2018-01',0,8,[fake(x,0),fake(x,1,offset=1),fake(x,2),fake(x,3,length=z.MS-1),fake(x,4,n=0),fake(x,6)])
        self.assertEqual(x.st[self.s][:7],bytes([z.V,z.NO,z.OVER,z.PART,z.ZERO,z.NO,z.V]))
        self.assertEqual(x.count['overlap'],2)
        self.assertEqual(x.slot(self.s,1),'shifted_intersects')
        self.assertEqual(x.slot(self.s,5),'no_raw')
        self.assertEqual(x.run(self.s,1),(1,5))
        self.assertEqual(x.raw[self.s][2],2)

    def test_reversed_has_record_but_no_interval(self):
        y=z.Market("legacy")
        name=y.names[0]
        y.fill(name,"2020-01",0,6,[fake(y,0),fake(y,1,length=-755001),fake(y,2)])
        self.assertEqual(y.st[name][:3],bytes([z.V,z.REV,z.V]))
        self.assertEqual(y.raw[name][:3],bytes([1,0,1]))
        self.assertEqual(y.slot(name,1),"reversed")
        self.assertEqual(y.count["any_reversed"],1)
        self.assertEqual(y.count["any_short"],0)
        with self.assertRaises(ValueError):self.x.fill(self.s,"2018-01",0,6,[fake(self.x,1,length=-755001)])

    def test_one_millisecond_without_overlap(self):
        x=self.x
        x.fill(self.s,'2018-01',0,8,[fake(x,0,offset=1,length=z.MS-1),fake(x,1)])
        self.assertEqual(x.st[self.s][:2],bytes([z.NO,z.V]))
        self.assertEqual(x.count['shifted'],1)
        self.assertEqual(x.count['overlap'],0)

    def test_bad_boundaries(self):
        x=self.x
        for rows in ([fake(x,1),fake(x,1)],[fake(x,3),fake(x,2)],[fake(x,3,length=z.MS+1)]):
            with self.assertRaises(ValueError):x.fill(self.s,'2018-01',0,8,rows)

    def test_cross_support(self):
        self.assertEqual([z.classify(4,3,k) for k in range(5)],['clear','isolated','shared','shared','common'])
        self.assertEqual(z.classify(3,4,3),'thin')
        self.assertEqual(z.classify(0,3,0),'no_support')

    def test_support_bounds(self):
        x=self.x
        x.total=10
        for s in x.names:
            x.st[s]=bytearray([z.CK])*10
            x.raw[s]=bytearray(10)
        for j,s in enumerate(x.names[:4]):
            x.st[s]=bytearray([z.NO,z.V,z.NO,z.NO,z.V,z.NO if j==0 else z.V,z.V,z.NO if j in (0,1) else z.V,z.V,z.NO])
            if j==3:x.st[s][2]=z.CK
        x.bounds={s:(1,8) for s in x.names}
        report,log=x.measure(0)
        self.assertEqual(report['slots']['boundary'],8)
        self.assertEqual(report['utc_hours'][3]['common'],2)
        self.assertEqual(report['episodes'][3]['common'],1)
        self.assertEqual(report['utc_hours'][4]['common'],1)
        self.assertEqual(report['utc_hours'][7]['thin'],4)
        self.assertEqual([r['category'] for r in log],['common','common','isolated','shared'])
        self.assertTrue(report['isolated'][0]['two_neighbors'])


if __name__=='__main__':unittest.main(verbosity=2)
