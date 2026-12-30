from unittest import TestCase
from itertools import combinations
import vote_barriers as b


def item(y,reason='clear',**kw):
    return dict(dict(tag='a',cycle=55,watch=False,good=True,market=True,approved=False,y=list(y),
                     lead=b.MUST<=set(y) and len(b.EXTRA&set(y))>=2,reason=reason,clean=reason=='clear'),**kw)


class BarrierTests(TestCase):
    def test_all_subsets(self):
        roles=sorted(b.m.ROLE)
        n=eligible=0
        for k in range(13):
            for subset in combinations(roles,k):
                row=item(subset)
                c=b.counts([row])
                # Logical ceiling even if the four quote voters could all agree.
                upper=set(subset)|b.QUOTES
                self.assertEqual(c['base'],int(b.m.MANDATORY<=upper and len(upper)>=10))
                eligible+=c['base']
                n+=1
        self.assertEqual((n,eligible),(4096,176))

    def test_disjoint(self):
        all_yes=set(b.m.ROLE)
        rows=[item(all_yes,'impact'),item(all_yes,'deferred',cycle=2),
              item(all_yes-{'DEV_WATCHER'},cycle=3),item(all_yes-b.EXTRA,cycle=4),
              item(all_yes,cycle=5),item(all_yes,cycle=6,approved=True)]
        self.assertEqual(b.counts(rows),dict(total=6,base=4,impact=1,other=1,base_clear=2,
            clear=4,required=1,holder=1,optional=1,held=1,approved=1))

    def test_avoid_double_count(self):
        v=b.counts([item(b.QUOTES)])
        self.assertEqual((v['required'],v['holder'],v['optional']),(1,0,0))

    def test_unverified(self):
        self.assertEqual(b.counts([item([],watch=True),item([],market=False),item([],good=False)])['total'],0)

    def test_unexpected(self):
        for rows in ([item([],lead=True)],[item([],approved=True)],[item([]),item([])],
                     [item(['unknown'])],[item([],clean=False)]):
            with self.assertRaises(ValueError):b.counts(rows)
