"""Synthetic calculations only. No market inputs."""
from itertools import product
from evidence import H, START, require, outcome, sol_hold, classify, pre_fixed
from frontier import blocked, budget, boundary, cut_winner, intersection


def checks():
    passed=[]
    def test(name,condition):
        require(condition,"fixture "+name)
        passed.append(name)
    series={t*H:(100.,98.) for t in range(1,7)}
    test("stop at equality in entry hour",outcome({**series,H:(100.,85.)},0,4)==("stop",H,.85))
    test("gap through stop takes worse opening",outcome({**series,2*H:(79.,75.)},0,4)==("stop",2*H,.79))
    test("first trigger precedes future gap",outcome({**series,2*H:(90.,80.),3*H:(70.,50.)},0,4)==("stop",2*H,.85))
    test("timed opening ignores its low",outcome({**series,5*H:(80.,70.)},0,4)==("time",5*H,.8))
    test("no current-bar purchase",outcome({**series,0:(200.,100.)},0,4)==("time",5*H,1.))
    for bad,why in [(1,"canceled"),(2,"unresolved"),(5,"unresolved")]:
        partial={k:v for k,v in series.items() if k!=bad*H}
        test(f"absent hour {bad} stays missing",outcome(partial,0,4)==(why,bad*H,None))
    test("hold without first price",sol_hold({5*H:(110.,95.)},0,6*H)[0] is None)
    test("hold gaps counted",sol_hold({H:(100.,99.),5*H:(110.,98.)},0,6*H)[1]["intervening_gaps"]==3)
    test("gap dominates counts",classify(1,0,105)==classify(0,1,112)=="UNRESOLVED")
    test("minimum count",classify(0,0,99)=="SHORT" and classify(0,0,100)=="ELIGIBLE")
    test("flat charge",pre_fixed(620000,1.,20)-6200==-8678)
    test("one microdollar is profit",boundary(1,100)["cap"]==0)
    test("cash tie fails",boundary(200,100)["at_next"]==0 and boundary(200,100)["cap"]==0)
    test("zero gain fixes no fee",boundary(0,115)["cap"] is None)
    test("SOL tie fails",boundary(30,5,30)["cap"] is None and boundary(30,5,22)["cap"]==0)
    test("SOL fee decreases once only",boundary(40,5,23)["cap"]==2)
    test("null limit differs from zero",intersection(None,0,1) is None and intersection(0,1,2)==0)
    sample=[dict(principal=620000,decision=i) for i in range(4)]
    test("earliest winner retained as deletion index",cut_winner(sample,[1,6,6,0])[:2]==(1,6))
    test("no winner leaves count intact",len(cut_winner(sample,[0,-1,-2,0])[2])==4)
    test("drop best without replacement",boundary(240,4)["cap"]==29 and boundary(240-60,3)["cap"]==29)
    test("first purchase reserve exact",budget(sample[:1],[0])["cap"]==90000)
    test("first payment unaffected by favorable future",blocked(sample,[90000000]*4,90001)["cash"]==START)
    test("negative past cannot use later gains",blocked(sample,[-600000,-610000,-620000,99000000],0)["index"]==3)
    test("smaller exact ticket controls funding",blocked([{**e,"principal":420000} for e in sample],
        [-400000,-400000,-400000,0],0) is None)
    count=0
    for n,b,s in product([2,3,5,13,100],range(-9,41),range(-5,21)):
        for sol in (None,s):
            expected=max((f for f in range(12) if b-2*n*f>0 and (sol is None or b-2*n*f>sol-2*f)),default=None)
            require(boundary(b,n,sol)["cap"]==expected,"brute-force sign check")
            count+=1
    return dict(named=passed,exhaustive_signs=count)
