"""A finite counting check conditional on additive control scores.
Synthetic tables only. Does not load price observations.
"""
from fractions import Fraction
from itertools import combinations,product
from math import prod,lcm,comb

SIZES = (6,3,2,2,4)
BELOW = 20


def guarantee():
    # Draw a block with each column balanced over its options, independently
    # permuted. Rows are individually uniform. Every block has the same mean.
    n = prod(SIZES)
    m = lcm(*SIZES)
    assert (n,m)==(288,12)
    # A nonconstant column has a value repeated between m/max(size) and
    # m-m/max(size) times. Conditionally on other columns, hitting any specified
    # vector requires this value at the prescribed subset of row locations.
    least_positions = min(comb(m,j*m//k) for k in SIZES for j in range(1,k))
    all_equal_upper = Fraction(1,least_positions)
    no_below_lower = 1-Fraction(BELOW*m,n)
    assert no_below_lower > all_equal_upper
    minimum_below_mean = -(-(1-all_equal_upper)*n//m)
    assert minimum_below_mean==24
    return {"table_cells":n,"block":m,"all_equal_upper":str(all_equal_upper),
            "no_below_lower":str(no_below_lower),"below_mean_minimum":minimum_below_mean}


def examples():
    # Options are feasible sums of 2 of 4, 2 of 3, 1 of 2, 1 of 2 and 1 of 4.
    pair = lambda row: sorted(map(sum,combinations(row,2)))
    examples = []
    for varying in (False, True):
        a,b = ([0,1],[0,2]) if varying else ([0,0],[0,0])
        columns = [pair([-60,60,180,420]),pair([-20,20,60]),a,b,[0,10,20,30]]
        assert tuple(map(len,columns))==SIZES
        scores=[sum(x) for x in product(*columns)]
        assert len(scores)==288 and sum(x<50 for x in scores)==20
        assert scores.count(50)==(1 if varying else 4)
        assert sum(scores)>50*288
        # Scale by a positive factor or shift all scores. The rank is unchanged.
        for denominator in (10000,10**20):
            diff = Fraction(sum(scores)-50*288,288*denominator)
            assert diff>0
        examples.append(dict(below=20,tied=scores.count(50),above=sum(x>50 for x in scores)))
    # Keeping the rank alone, without additivity, need not preserve the direction.
    other = [-100]*20 + [0] + [1]*267
    assert sum(x>=0 for x in other)==268 and sum(other)<0
    # If a tolerance is applied, all 268 inclusive results may be ties.
    eps = Fraction(1,10**12)
    scale = 2*eps/535
    columns = [pair([-24,24,72,168]),pair([-8,8,24]),[0,8],[0,4],[0,1,2,3]]
    scores = sorted(sum(x) for x in product(*columns))
    assert scores==list(range(288))
    illustrated = scores[-1]*scale
    assert sum(abs(illustrated-q*scale)<=eps for q in scores)==268
    assert sum(q*scale>illustrated for q in scores)==0
    assert sum(scores)*scale/288<illustrated
    return examples


if __name__=="__main__":
    print(guarantee(),examples())
