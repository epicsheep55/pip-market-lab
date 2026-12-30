"""Post-grid challenge to missing values, pass intervals and monetary metadata."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from audit import (FLOOR, TEAM, STEPS, STATES, check, digest, grid_path, summarize)
from replay import evaluate
from synthetic import exact


def test_synthetic():
    # Synthetic market parameters. No historical view is available to this script.
    empty = (0,0,0,0)
    controls = [
        ("exit_gross_zero", (10**6,10**4,10**4,empty,310_000_000_000_000,0,False)),
        ("exit_cost", (10**10,10**10,10**10,(5000,5000,100,100),100_000_000,0,False)),
        ("priced", (10**6,10**6,9802,empty,62_000_000_000,0,False)),
        ("exit_reserve", (10**6,10**6,9801,empty,62_000_000_000,0,False)),
    ]
    for status, args in controls:
        calculated = evaluate(*args)
        check(calculated==exact(*args) and calculated[0]==status, "Synthetic edge differs")
    states = set(json.loads((HERE/"Seal.json").read_bytes())["outcomes"])
    check(states | {s for s,_ in controls} == STATES,"An outcome has no synthetic example")
    # One exact equality, a loss threshold miss, a later recovery, then an absent value.
    grid = dict.fromkeys(STEPS,("exit_rounded_zero",None,None))
    for cut, net in ((0,FLOOR), (1,FLOOR-1), (2,FLOOR+1), (4,FLOOR)):
        grid[cut] = ("priced",net+2,net)
    values, passing = summarize(grid,1)
    check(passing=={0,2,4}, "Incorrect threshold")
    check(values["intervals"]==[[0,0],[2,2],[4,4]],"Recovered pass missed")
    check(values["neighboring_increases"]==1 and values["negative"]==4,
          "Unpriced case treated as zero cash or an increase")
    check(values["samples"][5]["vs_floor"] is None, "Unpriced margin fabricated")
    return dict(synthetic_price_cases=len(controls), synthetic_price_statuses=len(STATES),
                disjoint_equalities_and_recoveries=values["intervals"])


def metadata():
    mine = json.loads((HERE/"Review-1.json").read_bytes())
    lead = json.loads((TEAM/"Replay.json").read_bytes())
    check(lead["points"]==mine["total_grid_points"]==120_000, "Incorrect number of grid rows")
    check(lead["independent_anchors"]==mine["anchors"]==24,"Anchor count mismatch")
    matched = 0
    fields = 0
    for window in mine["windows"]:
        section = lead["intervals"][window]
        check(section["sample"]==window,"Sample label mismatch")
        body = gzip.decompress(grid_path(window).read_bytes())
        check(hashlib.sha256(body).hexdigest()==section["csv_sha256"],"Decompressed grid differs")
        check(digest(grid_path(window))==mine["source_sha256"][grid_path(window).name],"Grid changed")
        first = mine["windows"][window]["funding"]
        price,gas = first["mark_micro"],first["network_leg"]
        dated = first["dated_costs"]["5080"]
        expected = dict(admitted=0,cap=800_000,cash_retained=8_000_000,
                        bridge_deposit=dated["bridge"], target_deposit=dated["target"],
                        funding_both=dated["initial_with_both"],funding_target=dated["target_only"],
                        funding_reuse=620_000+2*gas, gross_floor=FLOOR+2*gas, net_floor=FLOOR,
                        network_leg=gas, mark_micro=price, provisional_minimum=first["provisional_minimum"],
                        provisional_reserve=first["provisional_minimum"]-400_000,
                        provisional_ticket=first["provisional_full"])
        check(section["funding"]==expected,"Different funding check")
        fields += len(expected)
        groups = {f"{r['rank']}_{r['reserves']}": r["matched_points"] for r in section["results"]}
        check(len(section["results"])==len(groups)==6,"Incorrect group count")
        check(set(groups)==set(mine["windows"][window]["reviews"]),"Group labels disagree")
        check(all(number==10_000 for number in groups.values()),"Incomplete match run")
        matched += sum(groups.values())
    return dict(both_file_hashes=True, recorded_matching_scenarios=matched, funding_fields=fields)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--record",action="store_true")
    args=parser.parse_args()
    paths = [Path(__file__), TEAM/"Replay.json", HERE/"Review-1.json", HERE/"Seal.json"]
    receipt=dict(challenge=test_synthetic(),crosscheck=metadata(),sha256={p.name:digest(p) for p in paths})
    printed=json.dumps(receipt,sort_keys=True,indent=2)+"\n"
    saved=HERE/"Controls.json"
    if args.record:
        with saved.open("x",encoding="utf-8",newline="\n") as f:
            f.write(printed)
    check(saved.read_text(encoding="utf-8")==printed,"Changed control receipt")
    print(printed)
