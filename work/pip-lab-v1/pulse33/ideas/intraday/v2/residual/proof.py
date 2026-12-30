"""Recheck the 35 invented clock cases and isolate inconsistent feed evidence."""
from hashlib import sha256
from pathlib import Path
import json
import runpy

HERE = Path(__file__).resolve().parent


def proof(analyze, fixture):
    # Both rounds claim IEX independently in the receipt and in the row.
    def pair():
        a,b = fixture()
        for i,r in enumerate((a,b)):
            r.update(feed="iex", monotonic_ns=(1000+900*i)*10**9)
            r["rows"][0].update(z="C", ax="V", bx="V", c=["R"], feed="iex")
        return a,b

    def outcome(a,b,want):
        result = analyze(a,b)
        assert result["eligible"] is False and result["orders"]==0
        assert result["summary"]["requested"]==len(result["rows"])==18
        stock, = [r for r in result["rows"] if r["symbol"]=="AAPL"]
        assert all(stock[k] is want for k in ("descriptive","supported","tighter"))
        for r in result["rows"]:
            if r["symbol"]=="AAPL" and want:
                continue
            assert all(r[k] is False for k in ("descriptive","supported","tighter"))
            assert set(r["budgets"])=={"8","40000"}
            for cell in r["budgets"].values():
                assert cell["affordable"] is cell["stress_affordable"] is None
                assert cell["supported"] is cell["resilient"] is False
        return stock["reasons"]

    outcome(*pair(),True)
    withheld = {}
    # The clock, prices and every other proof tag stay fixed during the feed change.
    a,b = pair()
    b["rows"][0]["feed"]="sip"
    withheld["contradictory_row_feed"]=outcome(a,b,False)
    a,b = pair()
    b["feed"]="sip"
    withheld["contradictory_header_feed"]=outcome(a,b,False)
    a,b = pair()
    b["rows"].pop()
    b["requested"]-=1
    withheld["one_symbol_removed"]=outcome(a,b,False)
    a,b = pair()
    b["rows"][-1]=b["rows"][-2].copy()
    withheld["duplicate_missing_slot"]=outcome(a,b,False)
    a,b = pair()
    a["source"]="unverified source"
    withheld["changed_source"]=outcome(a,b,False)
    assert all(withheld.values())
    return dict(positive_anchor=1,held=withheld)


def check():
    if not __debug__:
        raise RuntimeError("Requires assertions")
    for fn,h in [
        (HERE.parent/"analyze.py","5b78f32309cfa0d02f6b58926c61804e9ece9a19feaba6405ff06a2556152296"),
        (HERE/"fixture.py","b15bc4faff5aa3b79c57705804d6fc169e5e5546f539c2cded397979864def1c"),
        (HERE/"check.py","5352b33474a0288ebeb3aebdd651b164b5682abce4ec8c4995686cbfa52574f6"),
        (HERE/"Expected.json","783441eabc80a168dc8de0c6cae640f15beed87f908603844c1b0dd6d014e7f9")]:
        assert sha256(fn.read_bytes()).hexdigest()==h,fn.name
    analyze = runpy.run_path(str(HERE.parent/"analyze.py"))["analyze"]
    matrix = runpy.run_path(str(HERE/"check.py"))
    assert matrix["check"]()==json.loads((HERE/"Expected.json").read_bytes())
    clocks = matrix["audit"](analyze)
    tags = proof(analyze,runpy.run_path(str(HERE/"fixture.py"))["fixture"])
    return dict(synthetic=True,orders=0,clocks=clocks,scope=tags)


if __name__=="__main__":
    print(json.dumps(check(),indent=2))
