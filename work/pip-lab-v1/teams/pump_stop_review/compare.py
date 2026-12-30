"""Compare the sealed independent run to the later primary results, without importing either."""
from collections import Counter
from fractions import Fraction as Q
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
PRIMARY=HERE.parents[1]/"pilot_rules"
PIN="eaab25d8543323d4da46a20475b98babc7321f69726bfbab4969b1d92bf17444"


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def recompute(row,anchor):
    tier=0
    ticks=[]
    quantities=[]
    counts=Counter()
    for e in row["log"]:
        timing={"elapsed":e["due"]-anchor,"delay":None if e["observed"] is None else e["observed"]-e["due"]}
        assert tier==e["tier"]
        if e["trigger"]=="hold":
            counts["wait"]+=1
            ticks.append(dict(**timing,result="wait"))
        elif e["trigger"]=="gap":
            counts["gap"]+=1
            ticks.append(dict(**timing,result="gap",issue=e["reason"]))
        elif e["result"]=="below_tier":
            counts["net_failed"]+=1
            ticks.append(dict(**timing,result="too_small",signal=e["trigger"]))
            assert e["request"]>=1 and e["before"]==e["after"]
        elif e["result"]=="ok":
            counts[e["trigger"]]+=1
            ticks.append(dict(**timing,result="sale",signal=e["trigger"]))
            quantities.append(dict(**timing,trigger=e["trigger"],sold=e["request"],fee=e["assumed_fee"],
                                   credited=e["gross"],remaining=e["after"]))
            tier+=int(e["trigger"] in ("first","second"))
        else:
            raise ValueError("Unpriced attempts require inspection")
    assert not row["gaps"] and row["strict_at_gap"] is None
    final=dict(tier=tier, remaining=row["raw_left"], sale_proceeds=row["gross"],
               sale_fees=row["exit_fees"],available_change=row["spendable_change"],
               unallocated=row["cost_remaining"],realized=row["booked_profit"],
               closed_change=row["closed_result"])
    ref=row["timed"]
    assert Q(final["realized"])-Q(final["unallocated"])==final["available_change"]
    return dict(size=ref["quantity"],principal=row["input"],basis=ref["basis"],counts=dict(counts),
                ticks=ticks,sales=quantities,until_gap=None,conditional=final)


def audit():
    assert sha(HERE/"Seal.json")==PIN
    for name,h in read(HERE/"Seal.json").items():
        assert sha(HERE/name)==h
    independent=read(HERE/"Evidence.json")
    evidence=read(PRIMARY/"Paths-2.json")
    primary=evidence["results"]
    assert sha(PRIMARY/"Design-2.json")==evidence["seal"]
    design=read(PRIMARY/"Design-2.json")
    prior=read(PRIMARY/"Design.json")
    assert prior["active"]==design["active"]
    assert all(design["implementation"][file]==h for file,h in prior["implementation"].items())
    for name,h in design["implementation"].items():
        assert sha(PRIMARY/name)==h
    assert primary["acquisition_prohibited"] and not independent["admissible_entries"]
    assert independent["coverage"]["leader"]==primary["lead"]
    assert primary["buy_delay"]==0 and independent["entry"]==1792106405
    assert primary["reserve"]==[dict(minimum=z["minimum"],provisional=str(z["provisional"]),
            required=str(z["required"]),limit=z["cap"],fit=not z["blocked"]) for z in independent["provisional"]]
    targets={(x["principal"],x["accounts"],x["cadence"]):x for x in primary["paths"]}
    assert len(targets)==len(primary["paths"])==len(independent["runs"])==12
    totals=Counter()
    closes=negative=observations=0
    for row in independent["runs"]:
        key=row["input"],row["accounts"],row["seconds"]
        target=targets.pop(key)
        assert target["timed"]==row["timed"]["spendable"]
        assert target["passive"]==row["timed"]["passive"]
        assert target["scanned"]==len(range(independent["entry"]+key[-1],independent["cutoff"],key[-1]))
        yes=recompute(row,independent["entry"])
        assert set(yes)==set(target["path"])
        for k,value in yes.items():
            assert value==target["path"][k],(key,k)
        observations+=len(yes["ticks"])
        totals.update(yes["counts"])
        if row["closed_result"] is not None:
            closes+=1
            negative+=int(row["closed_result"]<0)
    assert not targets
    unique={e["observed"] for row in independent["runs"] for e in row["log"]}
    exact=sum(e["observed"]==e["due"] for row in independent["runs"] for e in row["log"])
    return dict(independent_seal=PIN,primary_design=evidence["seal"],primary_sha256=sha(PRIMARY/"Paths-2.json"),
                distinct_sampled_seconds=len(unique),matched_due_seconds=exact,
                comparison_code=sha(Path(__file__)),matched_paths=12,matched_observations=observations,
                counts=dict(totals),complete=closes,losses_among_complete=negative,still_open=12-closes,
                precluded_by_entry=12,actual_orders=0)


if __name__=="__main__":
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and
            sys.dont_write_bytecode and sys.flags.no_site):
        raise SystemExit("Use isolated Python 3.12")
    encoded=(json.dumps(audit(),indent=2,sort_keys=True)+"\n").encode()
    output=HERE/"Agreement.json"
    if sys.argv[1:]==["--write"] and not output.exists():
        with output.open("xb") as f:
            f.write(encoded)
    assert output.read_bytes()==encoded
    print(encoded.decode())
