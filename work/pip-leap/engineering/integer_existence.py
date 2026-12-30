"""Synthetic existential diagnostics, independent of route selection.

No observations, file access or optimizer. The test driver constructs fictitious
frames only. All model arithmetic comes from the frozen independent reader.
"""
from fractions import Fraction as F
import affordability_exact as m


def _check(yes):
    if not yes:
        raise ValueError("invalid synthetic proof")


def _any_positive(q, left, right, cost):
    """Existence on a known supported range with nondecreasing integer q."""
    _check(type(left) is int and type(right) is int and 0 < left <= right)
    _check(type(cost) is F and cost >= 0)
    threshold = cost.numerator // cost.denominator + 1
    stack = [(left, right, q(right))]
    while stack:
        lo, hi, y = stack.pop()
        _check(type(y) is int and y >= 0)
        if y >= hi + threshold:
            return True
        if y < lo + threshold:
            continue
        mid = (lo+hi)//2
        _check(lo <= mid < hi)
        stack.append((mid+1,hi,y))
        stack.append((lo,mid,q(mid)))
    return False


def _probe(frame, path, gross):
    out, why = m._walk(frame,path,gross)
    if out is not None:
        return 0,out
    failure = why.rsplit("/",1)[-1]
    if failure in ("ZERO_NET","DUST"):
        return -1,None
    if failure in ("END","VAULT"):
        return 1,None
    raise ValueError("unresolved source")


def _preflight(frame,path):
    if not m._has_bank(frame):
        return "MISSING"
    status = "READY"
    for x,y in path:
        key = f"{x}-{y}"
        p = frame["pools"][key if key in m.POOLS else f"{y}-{x}"]
        if not p["ok"]:
            status = "MISSING"
        elif not m._inside(p,p["sqrt"]):
            return "NO_INTERIOR"
    return status


def _partition(probe,lo,hi):
    """First not-low and first high. Only for a proved LOW* OK* HIGH* map."""
    _check(type(lo) is int and type(hi) is int and 0 < lo <= hi)
    def first_at_least(kind):
        a,b = lo,hi+1
        while a < b:
            k = (a+b)//2
            flag = probe(k)[0]
            _check(type(flag) is int and flag in (-1,0,1))
            if flag >= kind:
                b = k
            else:
                a = k+1
        return a
    first,stop = first_at_least(0),first_at_least(1)
    _check(lo <= first <= stop <= hi+1)
    for k in {lo,first-1,first,stop-1,stop,hi}:
        if lo <= k <= hi:
            _check(probe(k)[0] == (-1 if k < first else 0 if k < stop else 1))
    return first,stop


def _summary(n,excluded,unresolved,exists):
    if n is None:
        return dict(status="UNKNOWN_DOMAIN",domain=None,excluded=None,
                    supported=None,unresolved=None,exists=None)
    supported=n-excluded-unresolved
    _check(all(type(k) is int and k>=0 for k in (n,excluded,unresolved,supported)))
    if n==0:
        status="EMPTY_DOMAIN"
    elif unresolved:
        status="UNKNOWN"
    elif supported==0:
        status="NO_SUPPORTED_SIZE"
    else:
        status="FULL" if supported==n else "PARTIAL"
    if unresolved and exists is not True:
        exists=None
    return dict(status=status,domain=n,excluded=excluded,supported=supported,
                unresolved=unresolved,exists=exists)


def synthetic_case(a,b,route,h):
    """For synthetic 2a/2b fixtures only. Return counts and existential status."""
    _check(type(route) is str and route in m.ROUTES and type(h) is int and h in m.HYPOTHESES)
    frames = {"2a":a} if b is None else {"2a":a,"2b":b}
    m._validate(frames)
    sa = m._spot(a)
    if sa is None:
        return _summary(None,None,None,None)
    lo,hi = m.MINIMUM,m._open(sa,h)["stake"]
    if hi is None:
        return _summary(0,0,0,False)
    n = hi-lo+1
    path = m.ROUTES[route]
    reverse = tuple((y,x) for x,y in reversed(path))
    gate = _preflight(a,path)
    if gate == "NO_INTERIOR":
        return _summary(n,n,0,False)
    if gate != "READY":
        return _summary(n,0,n,None)
    def entry(x):
        return _probe(a,path,x)
    l,r = _partition(entry,lo,hi)
    if l==r:
        return _summary(n,n,0,False)
    if not m._time(a,b):
        return _summary(n,n-(r-l),r-l,None)
    gate = _preflight(b,reverse)
    if gate == "NO_INTERIOR":
        return _summary(n,n,0,False)
    if gate != "READY":
        return _summary(n,n-(r-l),r-l,None)
    def settle(x):
        status,lot = entry(x)
        _check(status==0 and lot is not None)
        return _probe(b,reverse,lot)
    l,r = _partition(settle,l,r-1)
    if l==r:
        return _summary(n,n,0,False)
    sb = m._spot(b)
    if sb is None:
        return _summary(n,n-(r-l),r-l,None)
    cost=((h+m.CHARGE)*sa+m.CHARGE*sb)/1000
    exists=_any_positive(lambda x:settle(x)[1],l,r-1,cost)
    return _summary(n,n-(r-l),0,exists)

