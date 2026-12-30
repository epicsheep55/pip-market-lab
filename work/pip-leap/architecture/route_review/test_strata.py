from strata import *
import unittest

def fake(items):
    a=v.Counts()
    f=v.Counts()
    for name,n,k in items:
        a.add(k,name);f.add(str(n),name)
    return dict(mints=len({k for k,_,_ in items}),reviews=len(items),
                route=dict(all=a.save(),factors=f.save()))
class BOnly(unittest.TestCase):
    def test_array(self):
        items=[('secret1',2,'cost'),('secret1',3,'full_impact'),('secret1',4,'incomplete_entry'),
           ('secret2',2,'overlap_exit'),('secret3',2,'overlap_exit'),('secret4',3,'unsupported_entry')]
        result=counts(items,fake(items))
        self.assertEqual([list(r.values())for r in result],[[0,0,1,0],[1,0,0,0],[1,0,0,0],[1,1,2,1]])
        self.assertTrue(all(tuple(row)==FIELDS for row in result))
        self.assertNotIn('secret',str(result))
    def test_mismatch(self):
        items=[('x',2,'cost'),('y',3,'cost')]
        self.assertRaises(ValueError,counts,items[:1],fake(items))
    def test_unaligned(self):
        self.assertRaises(ValueError,counts,[('a',1,'cost')],{})
    def test_duplicate(self):
        items=[('x',3,'cost'),('x',4,'cost')]
        self.assertEqual(counts(items,fake(items)),[dict(zip(FIELDS,[0,0,2,2]))])
    def test_empty(self):
        self.assertEqual(counts([],fake([])),[])
if __name__=='__main__':unittest.main()
