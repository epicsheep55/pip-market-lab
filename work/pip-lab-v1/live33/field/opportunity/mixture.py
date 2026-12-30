"""Algebraic disproof using the two selected pre-release examples only."""
from fractions import Fraction as F


def compare(n, reports, requests, pairs):
    if n == 0 or any(x is None for x in (n,reports,requests,pairs)):
        return None
    assert all(type(k) is int and 0<=k<=n for k in (n,reports,requests,pairs)) and pairs<=requests
    # Candidate-weighted (report,check,pair) points (0,0,0) and (1,1/2,1/2).
    # Matching the first coordinate fixes the weight of the second point.
    r,q,p = (F(x,n) for x in (reports,requests,pairs))
    return dict(weight=str(r), implied_check_and_pair_rate=str(r/2),
                actual_check_rate=str(q),actual_pair_rate=str(p),
                simultaneous_match=(q==p==r/2))


def verify():
    assert compare(3,0,0,0)['simultaneous_match']
    assert compare(2,2,1,1)['simultaneous_match']
    assert compare(5,2,1,1)['simultaneous_match']
    assert not compare(3,3,0,0)['simultaneous_match']
    assert compare(0,0,0,0) is None and compare(3,None,0,0) is None
    for a in range(13):
        for b in range(13):
            if a+b:
                assert compare(3*a+2*b,2*b,b,b)['simultaneous_match']


if __name__ == '__main__':
    verify()
