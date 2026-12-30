"""Synthetic predecessor tests, with an independent exhaustive backward search."""
from copy import deepcopy
from itertools import product
from pathlib import Path
from runpy import run_path
import unittest

links = run_path(str(Path(__file__).with_name("audit.py")))["links"]
A = (1,2,500000)
B = (1,2,750000)
C = (1,3,500000)
D = (4,2,500000)


def rows(*keys):
    return [dict(i=i,asset=a,pool=p,principal=s) for i,(a,p,s) in enumerate(keys)]


class PriorLinks(unittest.TestCase):
    def test_empty_and_first(self):
        self.assertEqual(links([]),[])
        self.assertEqual(links(rows(A)),[dict(prior=None,market_prior=None,size_switch=False)])

    def test_a_b_a_resumes_the_exact_track(self):
        self.assertEqual(links(rows(A,B,A,A,B)),[
            dict(prior=None,market_prior=None,size_switch=False),
            dict(prior=None,market_prior=0,size_switch=True),
            dict(prior=0,market_prior=1,size_switch=True),
            dict(prior=2,market_prior=2,size_switch=False),
            dict(prior=1,market_prior=3,size_switch=True)])

    def test_interleaved_keys_do_not_share_a_predecessor(self):
        series = rows(A,C,B,D,C,D,A)
        saved = deepcopy(series)
        actual = links(series)
        self.assertEqual([r["prior"] for r in actual],[None,None,None,None,1,3,0])
        self.assertEqual([r["market_prior"] for r in actual],[None,None,0,None,1,3,2])
        self.assertEqual([r["size_switch"] for r in actual],[False,False,True,False,False,False,True])
        self.assertEqual(saved,series)

    def test_backwards_search_all_sequences_of_length_five(self):
        for sequence in product((A,B,C,D),repeat=5):
            found = links(rows(*sequence))
            self.assertEqual(len(found),5)
            for i, key in enumerate(sequence):
                earlier = range(i-1,-1,-1)
                prev = next((j for j in earlier if sequence[j]==key),None)
                market = next((j for j in earlier if sequence[j][:2]==key[:2]),None)
                switch = market is not None and sequence[market][2]!=key[2]
                self.assertEqual(found[i],dict(prior=prev,market_prior=market,size_switch=switch))
                self.assertIs(type(found[i]["size_switch"]),bool)

    def test_duplicate_reordered_or_incomplete_indices(self):
        a,b,c = rows(A,B,A)
        for series in ([a,a], [a,c,b], [a,c], [b,c], [a,b,b,c], [a,dict(b,i=True)]):
            with self.subTest(series=series),self.assertRaises(ValueError):
                links(series)

    def test_missing_or_invalid_keys(self):
        for key in ("i","asset","pool","principal"):
            record = rows(A)[0]
            del record[key]
            with self.assertRaises(ValueError):
                links([record])
            for invalid in (None,True,False,-1,0.0,"0",[]):
                with self.subTest(key=key,value=invalid),self.assertRaises(ValueError):
                    links([dict(record,**{key:invalid})])
        for series in (None,(),{},[None],["bad"]):
            with self.assertRaises(ValueError):
                links(series)


if __name__ == "__main__":
    unittest.main()
