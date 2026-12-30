"""One isolated original slot. All inputs, clocks and staged checks are injected."""
from fractions import Fraction

N = 10**9
GAP = 2_125_000_000
EVENTS = ("entry", "entry_done", "sale", "sale_done", "finish", "review",
          "review_all", "publish", "publish_all")


def _need(value):
    if not value:
        raise ValueError


def _stamp(t, scale=1):
    _need(type(t) is tuple and len(t)==2 and all(type(x) is int for x in t))
    _need(0 < t[0]*scale < 253402300800*N and 0 <= t[1] < 2**64)
    return t[0]*scale, t[1]


def _floor(t):
    return t[0]//1000, t[1]


def _span(a,b,extra=0):
    _need(a[0] <= b[0] and a[1] <= b[1])
    return max(b[0]+extra-a[0], b[1]-a[1])


def _limits(c, p, base, anchor, stage):
    # The pinned guard expects exact nanoseconds. Account separately for the
    # unobserved 0..999 ns in each original floored cycle/anchor/stage stamp.
    def ns(x):
        return Fraction(str(x))*N
    headers=sorted(((ns(h.wall),h.tick_ns),ttl*N-ns(max(h.age,h.date_age)))
                   for h,ttl in ((p.mint_clock,30),(p.price_clock,60)))
    (a,one),(b,two)=headers
    late=_span(b,anchor,999)+_span(anchor,stage,999)
    early=_span(a,b)+late
    initial=_span(base,a)+early
    life=min(one-early,two-late)
    for name,ttl in (("sale_at",120),("flow_at",120),("macro_at",600),("audit_at",600),
                     ("observed_at",90),("migration_at",90)):
        life=min(life,ns(getattr(c,name))+ttl*N-base[0]-999-initial)
    _need(life>=0 and initial<30*N)
    return initial,life


class Wire:
    def hold(self):
        self.ready=self.complete=False
        self.stamp=None
        self._at=-1

    def _advance(self,t):
        self._used+=_span(self.stamp,t)
        _need(self._used<=self._life and self._initial+self._used<30*N)
        if self._at<=4:
            _need(self._used<20*N)
            if self._at:
                _need(self._used-self._start<=12*N)
        self.stamp=t

    def step(self,name,c,proof,t,previous=None):
        """Supply clocks() immediately before validation. Return effective clocks() or None."""
        try:
            i=self._at
            _need(self.ready and i in (0,1,2,3,4,5,7) and type(name) is str and EVENTS[i]==name)
            _need(c is self._c and proof is self._proof)
            low,tick=_stamp(t,1000)
            _need(low+999>=self.stamp[0])
            begin=max(low,self.stamp[0]),tick
            self._advance(begin)
            if i in (0,2):
                wall,mono=_stamp(previous,1000)
                _span(self._base,(wall,mono))
                _need(min(low-wall,tick-mono)>=GAP)
                if i==2:
                    _need(previous==_floor(self._entry))
                    wall=self._entry[0]
                else:
                    wall+=999
            else:
                _need(previous is None)
            if i==3:
                # The pinned gate has six events. Never infer the seventh
                # (an actual sale receipt) from the later validation finish.
                _need(self._checks.clear(c) is True)
                end=_stamp(self._checks.clock())
            else:
                _need(self._gate(name,c,proof,begin) is True)
                end=_stamp(self._gate.stamp)
            self._advance(end)
            if i in (0,2):
                _need(min(end[0]-wall,end[1]-mono)>=GAP)
                if i==0:
                    self._entry,self._start=end,self._used
            self._at+=1
            return _floor(end)
        except Exception:
            self.hold()
            return None

    def through(self,name,common_exact_ns):
        try:
            _need(self.ready and self._at in (6,8) and type(name) is str
                  and EVENTS[self._at]==name+"_all")
            self._advance(_stamp(common_exact_ns))
            _need(self._gate.through(name,common_exact_ns) is True)
            self._at+=1
            self.complete=self._at==len(EVENTS)
            return True
        except Exception:
            self.hold()
            return False


def bind(guard_bind,c,proof,*,cycle,base,anchor,stage,rate,checks):
    """Original stamps use (wall_us, tick_ns). checks.clock must supply exact ns on both axes."""
    w=Wire()
    w.hold()
    try:
        base,anchor,stage=(_stamp(t,1000) for t in (base,anchor,stage))
        _need(type(cycle) is type(proof.cycle) is int and 1<=cycle<=12 and cycle==proof.cycle)
        w._initial,w._life=_limits(c,proof,base,anchor,stage)
        w._gate=guard_bind(c,proof,cycle=cycle,base=base,anchor=anchor,stage=stage,rate=rate,checks=checks)
        w._base,w._c,w._proof,w._checks=base,c,proof,checks
        w._at,w._used,w.stamp,w.ready=0,0,stage,True
    except Exception:
        w.hold()
    return w
