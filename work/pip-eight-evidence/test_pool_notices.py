import json,unittest
import pool_notices as p


class PoolNotes(unittest.TestCase):
    def test_only_allowlisted_messages(self):
        msg=next(iter(p.STATUS))
        raw=b''.join((json.dumps(dict(at=t,message=m))+'\n').encode()for t,m in
                     [(0,msg),(1,msg),(2,msg+' extra'),(3,'unknown'),(4,{}),(5,msg)])
        self.assertEqual(p.extract(raw+b'{"at":5',1,5),[[1,'pool_or_age']])

    def test_overlapping_votes(self):
        self.assertEqual(p.link(10,[10,20],[],[[22,'pool']]),'unclear')
        self.assertEqual(p.link(20,[10,20],[],[[22,'pool']]),'unclear')

    def test_overlapping_notices(self):
        self.assertEqual(p.link(10,[10],[[19,'buy']],[[28,'pool']]),'unclear')
        self.assertEqual(p.link(10,[10],[],[[19,'pool'],[28,'older']]),'unclear')

    def test_inclusive_cutoff_and_no_match(self):
        self.assertEqual(p.link(10,[10],[],[[40,'older']]),'older')
        self.assertIsNone(p.link(10,[10],[],[[41,'older']]))

    def test_coverage(self):
        self.assertEqual(set(p.LABELS),set(p.STATUS.values()))
        self.assertTrue(all(k not in p.m.NOTICE for k in p.LABELS))
