"""Read-only reconciliation. Only the approved archived plan, calendar and history are inputs."""
from copy import deepcopy
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import subprocess
import sys

ROOT=Path(__file__).resolve().parent


def load(name):
    return json.loads((ROOT/name).read_bytes())


def code(name):
    return run_path(str(ROOT/name))


def verify():
    if (sys.version_info[:2]!=(3,12) or not sys.flags.isolated or sys.flags.optimize or
            not sys.flags.no_site or not sys.dont_write_bytecode):
        raise ValueError("Use Python 3.12 -B -I -S")
    pins=load("Release.json")
    for name, expected in pins.items():
        path=ROOT/name
        assert path.resolve().is_relative_to(ROOT)
        assert sha256(path.read_bytes()).hexdigest()==expected,name
    owners=load("Owners.json")
    assert len(owners)==3 and {o["id"] for o in owners}=={"costs","reversal","critic"}
    assert all(o["file"] in pins for o in owners)
    run=subprocess.run([sys.executable,"-B","-I","-S",str(ROOT/"simulate.py")],
                        capture_output=True,check=True,timeout=60)
    assert not run.stderr and len(run.stdout.splitlines())==1
    result=json.loads(run.stdout)
    assert json.dumps(result,allow_nan=False,sort_keys=True)==json.dumps(load("Result.json"),sort_keys=True)
    assert result["research_only"] is True and result["orders"]==result["confirmed_fills"]==0
    assert result["base_8_entries"]==0 and result["actual_commission"] is None
    model=code("simulate.py")
    coverage=code("reversal/check.py")
    money=code("critic/check.py")
    cal,source=model["read"]()
    rows=source["rows"]
    tickets,indices,skips=model["cover"](cal,rows)
    assert not skips and indices==coverage["coverage"](cal,rows)
    assert len(indices)==len(tickets)==result["available_pairs"]==20
    assert len({i for d,a,b in indices for i in (a,b)})==40
    assert coverage["locked_count"](rows)==result["locked_quotes"]==0
    assert coverage["tests"]()==42 and money["tests"]()==17
    ages=code("reversal/timing.py")["timing"](rows)
    assert ages["pairs_1s"]==20 and ages["slots_1s"]==40
    assert ages["min_age_ns"]==852499 and ages["max_age_ns"]==916271761
    assert ages["min_elapsed_ns"]==899232035310 and ages["max_elapsed_ns"]==900915419262
    # Drop every single slot in turn. No total is published for 19 pairs.
    for k in range(len(rows)):
        altered=rows[:k]+rows[k+1:]
        subset,match,_=model["cover"](cal,altered)
        assert match==coverage["coverage"](cal,altered) and len(match)==19
        partial,fees=model["aggregate"](subset)
        assert partial["movement_20"] is None and money["tails"](subset) is None
        assert all(item["net_20"] is None and item["fees_20"] is None and
                   item["net_19_without_best"] is None for item in fees.values())
    # A valid second quote must never replace a newly disqualified first one.
    locked=deepcopy(rows)
    q=locked[0]["data"][0]
    q["ap"]=q["bp"]
    assert coverage["locked_count"](locked)==1
    assert len(model["cover"](cal,locked)[0])==len(coverage["coverage"](cal,locked))==19
    independent=money["calculate"](tickets)
    tails=money["tails"](tickets)
    printed=model["show"]
    attr=result["attribution"]
    for bp,row in result["commission_bps_each"].items():
        for key,amount in independent[bp].items():
            assert row[key]==(printed(amount) if type(amount) is F else amount), (bp,key)
        expected=tails[bp]
        assert row["net_20"]==printed(expected["variants"]["all"]["net"])
        assert row["net_19_without_best"]==printed(expected["variants"]["without_best"]["net"])
        assert row["fees_20"]==printed(expected["commissions"])
        assert row["top_one_share"]==printed(expected["top_one_share"])
        assert row["top_three_share"]==printed(expected["top_three_share"])
        assert attr["movement_20"]==printed(expected["midpoint"])
        assert attr["entry_half_20"]==printed(expected["entry_half"])
        assert attr["exit_half_20"]==printed(expected["exit_half"])
        assert attr["spread_20"]==printed(expected["entry_half"]+expected["exit_half"])
    assert attr["midpoint_positive"]==11 and attr["wins_lost_to_spread"]==0
    assert not attr["spread_reversed_gain"] and all(attr["best_exceeds_spread_20"].values())
    assert tails["0"]["removals_to_nonpositive"]==4
    # Favorable counterfactual. Preserve fractional units and update both gross leg costs.
    no_spread=code("critic/followup.py")["no_spread"](tickets)
    terms=[model["terms"](t) for t in tickets]
    aggregate=sum(t["movement"]-F(5,10_000)*(1-t["entry_half"]+t["gross"]+t["exit_half"])
                  for t in terms)
    assert no_spread==aggregate and printed(no_spread)=="-0.004923735572"
    gross=tails["0"]["variants"]["all"]["net"]
    flat=gross/40
    assert 0<flat<F(1,100)
    assert all(t["gross"]-1-F(2,100)<0 for t in terms)
    assert printed(gross-F(40,100))=="-0.386847664344"
    return dict(verified=True,orders=0,pairs=20,calendar_tests=42,cost_tests=17,
                single_slot_omissions=40,timing=ages,net_midpoint_fills_5bp=printed(no_spread),
                flat_break_even_usd_per_side=printed(flat),
                alternative_one_cent_per_side_usd=printed(gross-F(40,100)))


if __name__=="__main__":
    print(json.dumps(verify(),allow_nan=False,sort_keys=True))
