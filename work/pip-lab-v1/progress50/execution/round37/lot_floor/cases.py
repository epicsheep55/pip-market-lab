"""Synthetic basis-point and percentage consistency controls."""
from decimal import Decimal
from fractions import Fraction
from math import nextafter
from pathlib import Path
from runpy import run_path

seed = run_path(str(Path(__file__).resolve().parents[1]/"seed.py"))["seed"]


def _reweight(steps, bps, shift=0):
    """Keep both routed totals unchanged. Shift only input atoms between branches."""
    assert len(steps) == 2
    for field in ("inAmount", "outAmount"):
        total = sum(int(h["swapInfo"][field]) for h in steps)
        left = total * bps // 10000 + (shift if field == "inAmount" else 0)
        assert 0 < left < total
        for hop, units in zip(steps, (left, total-left)):
            hop["swapInfo"][field] = str(units)
    for hop, weight in zip(steps, (bps, 10000-bps)):
        hop["bps"] = weight


def _exact(value, bps):
    """Independent numeric oracle with exact rational comparison and no rounding."""
    if type(value) not in (int, float, Decimal):
        return False
    try:
        return Fraction(str(value)) == Fraction(bps,100)
    except (ValueError, OverflowError):
        return False


def _bridge(row, side):
    steps = row[side]["routePlan"]
    return steps[:2] if side == "buy" else steps[-2:]


def cases():
    d = Decimal
    specs = (
        ("integer",5000,(50,50),"consistent","Whole percentages"),
        ("float_whole",5000,(50.0,50.0),"consistent","Integral float percentages"),
        ("decimal_whole",5000,(d("50.00"),d("5E+1")),"consistent","Decimal scale differs"),
        ("float_split",3333,(33.33,66.67),"consistent","Exact displayed float percentages"),
        ("decimal_split",3333,(d("33.330"),d("66.67")),"consistent","Two fractional percentages"),
        ("mixed_split",1250,(12.5,d("87.500")),"consistent","Mixed numeric representations"),
        ("basis_min",1,(0.01,d("99.99")),"consistent","One basis point branch"),
        ("null",3333,(None,None),"consistent","No explicit percentage evidence"),
        ("rounded",3333,(33,67),"ambiguous","Rounded integers still total 100"),
        ("hidden_branch",9999,(100,0),"ambiguous","Whole numbers hide a nonzero branch"),
        ("reversed",3333,(66.67,33.33),"contradiction","Correct total with reversed assignments"),
        ("one_basis",3333,(33.34,66.66),"contradiction","Opposite one basis point shifts"),
        ("float_neighbor",3333,(nextafter(33.33,34),66.67),"contradiction","Next representable float"),
        ("decimal_tail",3333,(d("33.330000000000000000000000000001"),d("66.67")),
         "contradiction","Nonzero tail beyond default Decimal precision"),
        ("bool",100,(True,99),"malformed","Boolean is not one percent"),
        ("text",3333,("33.33",66.67),"malformed","Quoted number"),
        ("array",3333,([33.33],66.67),"malformed","Array in percentage field"),
        ("negative",100,(-1,101),"contradiction","Invalid signs despite a total of 100"),
    )
    for side in ("buy","sale"):
        row = seed(side+"_absent","keep","consistent","Exact basis points without optional percentages",split=True)
        steps = _bridge(row,side)
        _reweight(steps,3333)
        for step in steps:
            del step["percent"]
        yield row
        row = seed(side+"_tiny","keep","consistent","One atom on a one basis point branch",split=True)
        steps = _bridge(row,side)
        if side == "buy":
            row["quantity"] = 10000
            row[side]["inAmount"] = "10000"
        else:
            row[side]["routePlan"][0]["swapInfo"]["outAmount"] = "10000"
        for step in steps:
            step["swapInfo"]["inAmount"] = "5000"
        _reweight(steps,1)
        steps[0]["percent"],steps[1]["percent"] = 0.01,d("99.99")
        assert steps[0]["swapInfo"]["inAmount"] == "1"
        yield row
        for key,bps,values,kind,why in specs:
            row = seed(side+"_"+key,"keep" if kind=="consistent" else "hold",kind,why,split=True)
            steps = _bridge(row,side)
            _reweight(steps,bps)
            for step,value in zip(steps,values):
                step["percent"] = value
            yield row
        for delta in (-2,-1,0,1,2):
            valid = abs(delta) <= 1
            row = seed(side+"_atoms_"+str(2+delta),"keep" if valid else "hold",
                       "consistent" if valid else "original_hold",
                       f"First branch debit shifted by {delta:+d} atoms with opposite offset",split=True)
            steps = _bridge(row,side)
            _reweight(steps,1250,delta)
            steps[0]["percent"],steps[1]["percent"] = 12.5,87.5
            yield row
        for key,value in (("float",5000.0),("bool",True),("mismatch",4999)):
            row = seed(side+"_bps_"+key,"hold","original_hold","Invalid basis point type or total",split=True)
            _bridge(row,side)[0]["bps"] = value
            yield row
        for key,value in (("ok",d("100.0")),("bad",99.99)):
            valid = key=="ok"
            row = seed(side+"_direct_"+key,"keep" if valid else "hold",
                       "consistent" if valid else "contradiction","Single target must carry all units",direct=True)
            row[side]["routePlan"][0]["percent"] = value
            yield row


if __name__ == "__main__":
    from collections import Counter
    seen, counts = set(), Counter()
    for row in cases():
        assert row["id"] not in seen
        seen.add(row["id"])
        assert row["sale"]["inAmount"] == row["buy"]["otherAmountThreshold"]
        assert row["buy"]["inAmount"] == str(row["quantity"])
        side = row["id"].split("_")[0]
        plan = row[side]["routePlan"]
        steps = plan if len(plan)==1 else _bridge(row,side)
        paid = [int(step["swapInfo"]["inAmount"]) for step in steps]
        total = sum(paid)
        request = row[side]["inAmount"] if side=="buy" or len(plan)==1 else plan[0]["swapInfo"]["outAmount"]
        assert total == int(request)
        original = (all(type(step["bps"]) is int and 1<=step["bps"]<=10000 for step in steps)
                    and sum(step["bps"] for step in steps)==10000 and
                    all(abs(amount-Fraction(total*step["bps"],10000))<=len(steps)-1
                        for amount,step in zip(paid,steps)))
        exact = original and all(step.get("percent") is None or _exact(step["percent"],step["bps"])
                                 for step in steps)
        assert original == (row["kind"]!="original_hold"), row["id"]
        assert exact == (row["expect"]=="keep"), row["id"]
        counts[row["kind"]] += 1
    print(len(seen),dict(counts))
