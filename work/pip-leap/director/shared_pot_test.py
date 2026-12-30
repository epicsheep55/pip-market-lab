"""Synthetic, deterministic, exact reference checks. No file or network inputs."""
from shared_pot import BEGIN, HALF, END, TEAMS, START, read, run, audit, normalize, gate, aliases
from fractions import Fraction as F
from decimal import Decimal as D
from itertools import permutations, product
import json


def paper(i, t=0, base=None, *, quote="USDT", yes=12, ask=1, bid=1,
          mark=900, minimum=F(1,2), team=None):
    at = BEGIN+t
    return dict(team=team or sorted(TEAMS)[i%9],symbol=(base or chr(65+i))+quote,
                at=at,yes=yes,ask=ask,bid=bid,mark=at+mark if bid is not None else None,
                minimum=minimum,state="measured" if bid is not None else "missing")


def refused(f):
    try:
        f()
    except ValueError:
        return
    raise AssertionError("unsupported input accepted")


def basic():
    t = [paper(i) for i in range(3)]
    near = [paper(3,1080),paper(4,F(1080001,1000))]
    r = run(t)
    assert r["final"] == START-4475
    assert [x[2] for x in r["log"]] == [820000,746000,671400,818360,744508,670057]
    assert r["max_seats"]==3 and r["max_outstanding"]==2237400 and r["without_best"]==-4475
    first = run(t+near)
    assert first["decisions"]["full"]==1 and first["decisions"]["debit"]==4
    assert first["final"]==START-4475-1640
    for order in permutations(t+near):
        assert run(list(order)) == first
    failures = {}
    for mask in product((False,True),repeat=5):
        edited = [dict(e,mark=None,bid=None,state="missing") if lost else e
                  for e,lost in zip(t+near,mask)]
        check = run(edited)
        n = next((i for i in (0,1,2,4) if mask[i]),None)
        assert check["halt_origin"] == n
        failures[n] = failures.get(n,0)+1
        if n is not None:
            assert check["final"] is None and check["without_best"] is None
            assert check["decisions"]["unevaluated"] == int(n<4)
        else:
            assert dict(check,tape=first["tape"]) == first
        if n == 1:
            assert check["free_at_stop"] == 6860960
            assert check["still_reserved"] == [(1,746000),(2,671400)]
    assert failures == {0:16,1:8,2:4,4:2,None:2}
    both = run([paper(0),paper(1,bid=None)]+near)
    assert both["log"][2][1:3] == ("debit",671400)
    assert both["halt_origin"]==1 and both["decisions"]["unevaluated"]==1


def checks():
    at = D("0.82000000000000000000000001")
    assert read(str(at)) == at
    for x, reason in ((None,"unknown"),(0,"unknown"),(-1,"unknown"),(at,"market"),
                      (5,"market"),(D(".82"),"debit")):
        p = [paper(1,minimum=x)]
        assert run(p)["decisions"][reason]==1
        alt = run(p,hypothetical=True)
        assert alt["decisions"]["debit"]==int(reason!="unknown")
    for stake in (419999,420000,420001,819999,820000,820001):
        for tail in range(10):
            choice = gate(10,False,10*stake+tail,[],paper(0,minimum=F(42,100)))
            expected = ("debit",min(stake,820000)) if stake>=420000 else ("small",None)
            assert choice == expected
    t = [paper(0),paper(1),paper(2),paper(3,0,"A",quote="USDC",minimum=None),
         paper(4,0,"B",quote="USDC",yes=10)]
    a = run(t,11)
    assert a["decisions"]["duplicate"]==1 and a["decisions"]["votes"]==1
    assert run(t,10)["decisions"]["duplicate"]==2
    assert run([paper(0,yes=10),paper(1,0,"A",yes=12,quote="USDC",bid=2)])["final"]>START
    assert run([paper(0,minimum=5,bid=None)])["final"]==START
    assert run([paper(0,minimum=5,bid=None)],hypothetical=True)["final"] is None
    for bad in [dict(at=END),dict(at=BEGIN-1),dict(ask=0),dict(yes=False),dict(yes=9),
                dict(mark=BEGIN+899), dict(mark=BEGIN+1081),dict(mark=None),
                dict(symbol="AUSD"),dict(team="tracking"),dict(state="missing"),
                dict(state="bad"),dict(value=3),dict(bid=0.5),dict(ask=D("NaN"))]:
        refused(lambda: run([dict(paper(0),**bad)]))
    refused(lambda:run([paper(0),paper(0)]))
    # Lexical tiebreaker exists even if a separately visible spacing anomaly is present.
    tied = [paper(2,0,"Z",team="ai"),paper(1,0,"A",team="ai")]
    assert [r["symbol"] for r in normalize(tied)] == ["AUSDT","ZUSDT"]
    assert len(aliases(normalize(tied))) == 1
    refused(lambda:read('{"k":1,"k":2}'))
    refused(lambda:read('Infinity'))
    assert aliases(normalize([paper(0,0),paper(0,1199)])) and not aliases(normalize([paper(0),paper(0,1200)]))


def witnesses():
    jobs = [paper(0,0,ask=100,bid=90),paper(1,1200,ask=100,bid=50,minimum=D(".8196"))]
    for rate,final in ((0,7788100),(20,7785878),(50,8194310)):
        j = run(jobs,bps=rate)
        assert j["final"]==final
        assert j["decisions"]["debit"]==1+(rate!=50)
    fragile = [paper(i,i,ask=9980,bid=b,minimum=F(42,100))
               for i,b in enumerate([9100,12000,11000])]
    s = run(fragile)
    assert s["best_positive"]==149200 and s["without_best"]==-6660
    t = [paper(0,10740,"A",ask=998,bid=1010,mark=1080),
         paper(1,10860,"A",ask=998,bid=1100,mark=1080),
         paper(2,10920,"B",ask=998,bid=950,mark=1080),
         paper(3,10980,"C",ask=998,bid=1010,mark=1080)]
    report = audit(t[:1], t[::-1], True)
    for k,expected in (("first_reset",8200),("second_reset",51414),("combined",-22386)):
        assert len(report[k]) == 12 and report[k][0]["vs_idle"] == expected
    assert audit(t[:1], t[1:],True)["combined"] is None
    assert audit(t[:1],t,False)["combined"] is None
    assert audit(None,t,True)["combined"] is None
    assert audit(t[:1],None,True)["combined"] is None
    assert audit([],[],True)["combined"][0]["price_evidence"] is False
    changed = [dict(t[0],yes=11)]+t[1:]
    assert audit(t[:1],changed,True)["combined_reason"] == "history mismatch"
    assert run([paper(0,HALF-BEGIN)])["settled"] == 1
    refused(lambda:audit([paper(0,HALF-BEGIN)],None,False))


def stress():
    # Independent single-sale oracle. Includes non-integer and submicro gross proceeds.
    total = 0
    for a,b,fee in product(range(1,16),range(1,16),(0,20,50)):
        q = run([paper(2,ask=a,bid=b)],bps=fee)
        exact = (820000*b*(10000-fee))//(a*10000)
        assert q["final"]-START == exact-820000
        total += 1
    # 20 groups of three can fit if spaced strictly over 18 minutes. Rotate teams.
    t = [paper(i,1081*(i//3),base="S"+str(i)) for i in range(60)]
    assert not aliases(normalize(t))
    assert run(t)["settled"]==60
    assert run(t[:30])["settled"]==30
    assert not aliases(normalize([paper(0),paper(0,1200)]))
    return total


def first_tests():
    basic()
    checks()
    witnesses()
    print("OK",stress(),"one-sale arithmetic cases, 120 orderings, 32 missing masks,",
          "60 size boundaries, 36-ledger split, input validation and cross-desk reversals.")


def more_witnesses():
    # Two positive independent resets conceal a loss despite identical admissions.
    one = [paper(0,10740,ask=499,bid=505),paper(1,10860,ask=499,bid=600),
           paper(2,12600,ask=499,bid=402)]
    assert not aliases(normalize(one))
    series = audit(one[:1],one,True)
    assert [series[k][0]["vs_idle"] for k in ("first_reset","second_reset","combined")] == [8200,3280,-3320]
    assert series["combined"][0]["decisions"]["debit"] == 3
    # A single micro-dollar can determine whether the next issuer clears its minimum.
    t = [paper(0,0,ask=820000,bid=739999),paper(1,1081,ask=819999,bid=820000),
         paper(2,2162,ask=2,bid=1,minimum=D(".82"))]
    verdict = run(t,bps=0)
    assert verdict["final"] == 7790000
    assert verdict["without_best"] + START == 7789999
    assert run(t[::2],bps=0)["final"] == 8199999
    # Gross is just above an integer, a premature floor would change the result.
    q = run([paper(0,ask=1640000,bid=2005)])
    assert q["log"][-1][2] == 1000
    assert 1002*998//1000 == 999



def orientation():
    # Identical admission counts can hide different admitted identities.
    jobs = [paper(i,t,ask=100,bid=b,minimum=D(".8196") if i==1 else D(".50"))
            for i,(b,t) in enumerate(zip([90,50,100,100,150],[0,1200,1201,1202,1203]))]
    for rate,final,ids in ((0,7788100,[0,1,2,3]),(20,7783074,[0,1,2,3]),
                           (50,8513415,[0,2,3,4])):
        r = run(jobs,bps=rate)
        assert r["final"] == final and r["decisions"]["debit"]==4
        assert [i for i,s,*tail in r["log"] if s=="debit"]==ids
    from shared_pot import selection_difference
    delta = selection_difference(run(jobs,bps=20),run(jobs,bps=50))
    assert delta==dict(common_change=-7196,second_only=326891,first_only=-410646,total=730341)
    refused(lambda:selection_difference(run(jobs),run(jobs[1:])))
    assert run([paper(0,minimum=F(41,50))])["tape"] == run([paper(0,minimum=D(".820"))])["tape"]
    # Cross-quote aliases and a subsecond time boundary.
    alias = [paper(0,0,"A",ask=499,bid=450,yes=10),paper(1,1080,"A",quote="USDC",ask=499,bid=450,yes=10),
             paper(2,F(1080001,1000),"A",ask=499,bid=600,minimum=D(".8198"),yes=10)]
    assert run(alias)["final"]==8361960
    assert run([alias[0],dict(alias[1],symbol="AAUSDC"),alias[2]])["final"]==8123400


def sensitivity():
    from shared_pot import panel,check_fee_order
    c = 0
    for lag,minimum,gross,last in product((1079,1080,1081,1200),
              (D(".8196"),D(".82"),F(42,100),None,5),
              (100,90,70,50),(100,150,None)):
        schedule = [paper(i,0 if not i else lag+i-1,ask=100,bid=b,minimum=minimum if i==1 else D(".50"))
                    for i,b in enumerate((gross,50,100,100,last))]
        tests = check_fee_order(panel(schedule))
        assert len(tests)==12
        if (lag,minimum,gross,last)==(1200,D(".8196"),90,150):
            r = tests[1]
            assert r["same_count"] and r["first_changed"]==1
            assert r["lower_cost_only"]==[1] and r["higher_cost_only"]==[4]
        c += len(tests)
    return c


if __name__=="__main__":
    more_witnesses()
    orientation()
    first_tests()
    print(sensitivity(),"matched fee-order checks")
