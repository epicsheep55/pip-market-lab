"""Synthetic edge and falsification tests before historical arithmetic."""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from freeze import require
from settled import START, HOUR, FIXED, GOAL, Lot, milestones, measure, original_ratio, price_net, ticket, illustrations


def checks():
    tests = []

    def test(description, ok):
        require(ok, description)
        tests.append(description)

    def reject(description, callback):
        try:
            callback()
        except ValueError:
            tests.append(description)
            return
        raise ValueError(description)

    def path(*values):
        return milestones(0, list(enumerate(values, 1)))

    test("initial point",path()["peak"]==START and path()["peak_time"]==0)
    test("no trades",path()["first"] is None and path()["low_time"]==0)
    test("exact hit",path(START)["doubled"]==1)
    test("interim hit",path(START,-START)["doubled"]==1 and path(START,-START)["prefix"]==START)
    test("one microdollar short",path(START-1)["doubled"] is None)
    test("one microdollar above",path(START+1)["doubled"]==1)
    test("first hit",path(START,-1,2)["doubled"]==1)
    test("earliest tied peak",path(6,-1,1)["peak_time"]==1)
    test("earliest drawdown",path(6,-1,1,-1)["low_time"]==2)
    test("equal balance recovery",path(6,-1,1,-1)["recovered"]==3)
    test("no recovery",path(8,-5,4)["recovered"] is None)
    test("later peak before greatest loss",path(-7,9,-8)["high_time"]==2)
    test("plus 25 percent then minus 20 percent",path(START//4,-START//4)["prefix"]==START)
    test("minus 25 percent then plus 25 percent",path(-START//4,3*START//16)["prefix"]==7_500_000)
    reject("duplicate settlement time", lambda: milestones(0, [(1,1),(1,1)]))
    reject("out of sequence", lambda: milestones(0, [(2,1),(1,1)]))
    test("original fixed ticket",ticket(START,False)==(620_000,"allow"))
    test("larger balance fixed",ticket(GOAL,False)==(620_000,"allow"))
    test("larger balance growth",ticket(GOAL,True)==(1_240_000,"allow"))
    test("one cent fall",ticket(START-1,True)==(610_000,"allow"))
    test("minimum refusal",ticket(4_000_000,False)[1]=="minimum")
    test("flat charges on round trip",price_net(620000,1.0)==-8678)

    class Fixture:
        def __init__(self, *values):
            self.values = values
        def bar(self, symbol, time):
            return self.values[time//HOUR-1]

    def trade(*values):
        return original_ratio(Fixture(*values), "X", 0, 2)

    a = (100,97)
    zero = (0,0)
    test("no opening",trade(zero,a,a)==("no_entry",HOUR,None))
    test("missing held hour",trade(a,zero,a)==("unpriced",2*HOUR,None))
    test("missing sale",trade(a,a,zero)==("unpriced",3*HOUR,None))
    test("opening gap through stop",trade(a,(70,65),a)==("stop",2*HOUR,0.7))
    test("threshold stop",trade((100,85),a,a)==("stop",HOUR,0.85))
    test("timed sale",trade(a,a,(120,119))==("time",3*HOUR,1.2))
    good = Lot(6*HOUR,"X",620000,1,9*HOUR,"time",1.2,price_net(620000,1.2))
    canceled = Lot(0,"X",620000,1,HOUR,"no_entry",None,None)
    unknown = Lot(12*HOUR,"X",620000,1,14*HOUR,"unpriced",None,None)
    a,b = measure(0,24*HOUR,[canceled,good],None)
    test("preserve post-cancellation sale",a["end"]==START+good.net and b["strict"]["n"]==0)
    test("remove top sale",b["without_top"]["prefix"]==START)
    a,b = measure(0,24*HOUR,[good,unknown],None)
    test("preserve prior balance",a["prefix"]==START+good.net and a["end"] is None)
    test("separate pending cash",b["outside_cash"]==START+good.net-620000-FIXED and b["reserved_sale_fee"]==FIXED)
    a,b = measure(0,24*HOUR,[good],None,12*HOUR)
    test("source censorship",a["unknown"]==12*HOUR and b["open_debit"]==0 and a["end"] is None)
    reject("no continuation after gap",lambda: measure(0,36*HOUR,[unknown,good],None))
    reject("no overspending",lambda: measure(0,36*HOUR,[Lot(0,"X",840000,1,HOUR,"unpriced",None,None)],None))
    rates = illustrations()
    test("integer payment crossing", [z["credits"] for z in rates["steady"]]==[70,36,15])
    test("strict subcent threshold",rates["steady"][1]["preceding_dollars"].startswith("15.999116"))
    return tests
