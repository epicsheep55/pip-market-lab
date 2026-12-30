"""Only the duration calendar, no observed data. Count shared endpoint roles."""
from functools import cache
from collections import Counter
from itertools import combinations

OFFSETS=(0,2,11)
STARTS=range(19,50)


def incidence(starts,offsets):
    use={}
    for s in starts:
        for d in offsets:
            use.setdefault(s+d,set()).add(s)
    return use


def min_missing(starts,offsets):
    # Any failure pattern covering the latest uncovered start must include one of
    # that start's three end packets. Branch on that choice and memoize the rest.
    use=incidence(starts,offsets)
    @cache
    def solve(t):
        if not t:return ()
        options=((j,)+solve(t-use[j])for j in [max(t)+d for d in offsets])
        return min(options,key=lambda a:(len(a),a))
    answer=solve(frozenset(starts))
    assert set().union(*(use[j]for j in answer))==set(starts)
    return sorted(answer)


def verify():
    use=incidence(STARTS,OFFSETS)
    assert sum(map(len,use.values()))==93
    assert Counter(map(len,use.values()))=={1:11,2:11,3:20}
    m=min_missing(STARTS,OFFSETS)
    assert len(m)==13
    test=0
    for n in range(1,10):
        starts=range(n)
        for offsets in [(0,2,3),(0,1,4),(0,2,11)]:
            u=incidence(starts,offsets)
            lower=len(min_missing(starts,offsets))
            assert all(len(set().union(*(u[j]for j in js)))<n
                       for js in combinations(u,lower-1))
            test+=1
    print(dict(roles=93,packets=len(use),minimum_lost_to_remove_all=len(m),
               witness=m,exhaustive_smaller_grids=test))

if __name__=='__main__':verify()
