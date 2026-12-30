"""R24–25 isolated arithmetic QA. All values are invented. No project imports or inputs.
Synthetic monetary amounts are micro-USD, raw quote units are millionths.
Use python -I -B r24-25-check.py. Functions are arithmetic fixtures only.
"""
import unittest
from fractions import Fraction as Q
from decimal import Decimal, localcontext
from math import floor, ceil

M, U = 10**6, 2**64 - 1
F, R, G = 10, 20, 1000             # invented lamport caps and reserve
V = Q(1)                            # synthetic micro-USD per lamport
A, B, C = Q(97,100), Q(95,100), Q(85,100)
RATES = (Q(995,1000),Q(1),Q(1005,1000))

def integer(n,lo,hi):
    return type(n) is int and lo <= n <= hi

def lohi(r):
    return min(Q(1),r),max(Q(1),r)

def plan_interval(m,cap,r,rent=R,measured=False):
    if not integer(rent,1,R) or (rent!=R and not measured):
        raise ValueError("planned rent")
    L,H=lohi(r)
    lower=ceil(m/L)
    if lower*H+(F+R)*V>cap:
        raise ValueError("full reserve")
    return lower,floor((cap-(F+rent)*V)/H)

def clamp(target,bounds):
    lower,upper=bounds
    return min(upper,max(lower,target))

def trial(plan,r):
    target=floor(plan/r)
    full=clamp(target,plan_interval(500000,M,r))
    if plan<(full+1)*r:
        return full,None
    return full,clamp(target,plan_interval(500000,M,r,5,True))

def band(ideal):
    return max(1,ceil(A*ideal)),min(U,floor(Q(103,100)*ideal))

def reverse_bounds(n,r,fee,rent,equity_room):
    L,H=lohi(r)
    cost=n*H+(fee+rent)*V
    return (ceil((B*n*H+(fee+F)*V)/L),
            floor((C*cost+F*V)/L)+1,
            ceil((cost+F*V-equity_room)/L))

def final_interval(r,m,cap,room,mark,rev,fee,rent):
    """Derived interval at fixed minimum mark and reverse raw units.
    No market, profile, quote validation or operational checks are included.
    """
    L,H=lohi(r)
    overhead,exit_fee=(fee+rent)*V,F*V
    fixed=min(mark,rev*L)
    delta=A*L-C*H
    if delta<=0:
        return (1,0)
    room_adj=room-overhead-exit_fee
    strict_overhead=C*overhead+exit_fee
    lower=max(1,ceil(m/L),floor(strict_overhead/delta)+1)
    upper=min(U,floor((cap-overhead)/H),
              floor((rev*L-(fee+F)*V)/(B*H)),
              ceil((fixed-strict_overhead)/(C*H))-1,
              floor((room_adj+fixed)/H),
              floor(room_adj/(H-A*L)))
    return lower,upper

def direct(n,r,m,cap,room,mark,rev,fee,rent):
    """Independent, unrearranged inequalities for the same subset."""
    L,H=lohi(r)
    cost=n*H+(fee+rent)*V
    net=min(mark,A*n*L,rev*L)-F*V
    return (integer(n,1,U) and n>=m and n*r>=m and cost<=cap
            and rev*L-(fee+F)*V>=B*n*H and net>C*cost and room-cost+net>=0)

def sale_slots(units,tier,remaining):
    sold=max(1,units//2)
    return sold,min(units-sold,2-tier)+sum(min(u,3-t) for u,t in remaining)

class Boundaries(unittest.TestCase):
    def test_lower(self):
        for rate,minimum,target in zip(RATES,(502513,500000,500000),(502512,500000,497512)):
            self.assertEqual(plan_interval(500000,M,rate)[0],minimum)
            self.assertEqual(floor(500000/rate),target)
            self.assertEqual(trial(500000,rate),(minimum,None))
            self.assertLess((minimum-1)*min(1,rate),500000)
            self.assertGreaterEqual(minimum*min(1,rate),500000)

    def test_full_reserve(self):
        self.assertEqual(plan_interval(500000,500030,Q(1)),(500000,500000))
        with self.assertRaises(ValueError):
            plan_interval(500000,500029,Q(1),19,True)

    def test_measured_trigger(self):
        amounts=(Q(999970),Q("999970.999"),Q(999971),Q(1000000))
        self.assertEqual([trial(p,Q(1)) for p in amounts],
            [(999970,None),(999970,None),(999970,999971),(999970,999985)])
        with localcontext() as ctx:
            ctx.prec=28
            for p,on in zip(("1.004970854","1.004970855","1.004970856"),(False,True,True)):
                self.assertEqual(Decimal(p)*M>=999971*Decimal("1.005"),on)
                self.assertEqual(floor(Q(p)*M/Q("1.005"))>999970,on)

    def test_price_bands(self):
        entry=Q(500000*10**6,2*M)
        out=Q(250000*2*M,10**6)/Q(".995")
        for ideal,expect in ((entry,(242500,257500)),(out,(487438,517587))):
            low,high=band(ideal)
            self.assertEqual((low,high),expect)
            self.assertTrue(low-1<A*ideal<=low<=high<=Q(103,100)*ideal<high+1)
        self.assertEqual(band(Q(3,2)),(2,1))
        self.assertEqual(band(Q(2**64))[1],U)
        self.assertEqual([97*2<=100*Q(p)<=103*2 for p in ("1.94","2.06","2.060001")],[True,True,False])

    def test_types(self):
        self.assertEqual([x for x in (True,0,1,10,11) if integer(x,1,F)],[1,10])
        self.assertEqual([x for x in (True,0,1,19,20,21) if integer(x,0,R)],[0,1,19,20])
        for x in (True,0,1,19,20,21):
            for mode in (True,False):
                allowed=type(x) is int and (x==R or mode and x in (1,19))
                try:
                    plan_interval(500000,M,Q(1),x,mode)
                except ValueError:
                    self.assertFalse(allowed)
                else:
                    self.assertTrue(allowed)
        self.assertTrue(integer(18,0,18))
        self.assertFalse(integer(19,0,18))
        self.assertFalse(integer(2**64,1,U))

    def test_reverse(self):
        for r,f,wanted in [(Q(1),3,475013),(Q(1),4,475014),(RATES[0],3,477400),(RATES[0],4,477402)]:
            self.assertEqual(reverse_bounds(500000,r,f,7,100000)[0],wanted)
            self.assertTrue((wanted-1)*r<475000+(f+F)*V<=wanted*r)
        self.assertEqual(reverse_bounds(500000,Q(1),3,7,15020),(475013,425019,485000))
        self.assertTrue(direct(500000,Q(1),1,M,15020,500000,485000,3,7))
        self.assertFalse(direct(500000,Q(1),1,M,15020,500000,484999,3,7))

    def test_strict_exit_and_rent(self):
        for mark,expected in [(85026,False),(85027,False),(85028,True)]:
            self.assertEqual(direct(100000,Q(1),1,M,M,mark,100000,10,10),expected)
        self.assertEqual(final_interval(Q(1),1,M,M,100000,100000,10,10)[0],226)
        self.assertEqual([direct(n,Q(1),1,M,M,100000,100000,10,10) for n in (225,226)],[False,True])
        self.assertEqual([direct(100000,Q(1),1,100020,M,85027,100000,10,x) for x in (9,10,11)],
                         [True,False,False])
        self.assertEqual(ceil((Q(85017)/C-100010)/V)-1,9)

    def test_equity(self):
        for room,wanted in ((15019,499966),(15020,500000),(15021,500033)):
            args=(Q(1),1,M,room,500000,500000,3,7)
            self.assertEqual(final_interval(*args)[1],wanted)
            self.assertTrue(direct(wanted,*args))
            self.assertFalse(direct(wanted+1,*args))

    def test_reserves(self):
        def check(lam,old):
            return old+1<=3 and lam-3-7>=G+3*F*(old+1)
        for i,lam in enumerate((1040,1070,1100)):
            self.assertTrue(check(lam,i))
            self.assertFalse(check(lam-1,i))
        self.assertFalse(check(10**6,3))
        for units,tier,wanted in ((5,0,(2,4,1050)),(1,1,(1,2,1030))):
            sold,slots=sale_slots(units,tier,[(1,0),(8,2)])
            self.assertEqual((sold,slots,3+7+G+F*slots),wanted)

    def test_three_caps(self):
        rate=RATES[-1]
        for costs,upper in ((30,994995),(17,995007),(10,995014)):
            self.assertTrue(upper*rate+costs<=M<(upper+1)*rate+costs)

    def test_interval_projection(self):
        # Each interval is compared with direct enumeration, including empty cases.
        trials=0
        for rate in RATES:
            for room in (15,35,200):
                for rent in (0,7,20):
                    for mark,rev in ((310,340),(330,310),(420,400)):
                        args=rate,50,400,room,mark,rev,3,rent
                        lo,hi=final_interval(*args)
                        self.assertEqual([n for n in range(1,401) if direct(n,*args)],list(range(lo,hi+1)))
                        trials+=1
        self.assertEqual(trials,81)

if __name__=="__main__":
    unittest.main(verbosity=2)

