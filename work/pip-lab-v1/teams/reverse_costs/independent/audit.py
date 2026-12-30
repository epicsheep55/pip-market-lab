"""Read only derived grid outputs and previously published aggregate amounts."""
import argparse
from collections import Counter
import csv
import gzip
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEAM = HERE.parent
PAST = TEAM.parent / "creative_pools" / "Supplement.json"
PAST_SHA = "45295fd8ac8f201d9a369d791f8fcc5333e2b9727b59c7e97bcf99d0c5ed987d"
SEAL_SHA = "ac5b28ae5957e21a71383c5cbf98da737cc5fd7a8beda9c64afb77e8a10ae9bc"
FIELDS = ("sample","rank","reserves","cut_bps","state","before_network_micro","after_network_micro")
STATES = {"entry_no_lamports","entry_net_zero","entry_lot_zero","entry_impact",
          "exit_gross_zero","exit_reserve","exit_cost","exit_impact","exit_rounded_zero","priced"}
MINIMUM = {"opening":926_311,"late":931_664}
TREATMENTS = ("unchanged","post_buy")
STEPS = set(range(10_000))
PRINCIPAL = 620_000
FLOOR = 589_000


def check(value, description):
    if not value:
        raise ValueError(description)


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def grid_path(window):
    return TEAM / f"Grid-{window}.csv.gz"


def funding(window, previous):
    # Minimum plus the provisional reserve, inverted independently at whole-cent marks.
    cap = 800_000
    price, remainder = divmod((MINIMUM[window]-400_000)*10**9,5_050_000)
    check(remainder == 0 and price%10_000 == 0,"Benchmark mismatch")
    def charge(lamports):
        return -((-lamports*price)//10**9)
    leg = charge(50_000)
    check(400_000+charge(5_050_000)==MINIMUM[window]>cap, "Unexplained provisional amount")
    check(620_000+charge(5_050_000)=={"opening":1_146_311,"late":1_151_664}[window],
          "Mismatch against full provisional total")
    check({r["rate"] for r in previous["dated"]}=={5080,2575},"Missing rate")
    charges = {}
    december = {}
    for schedule in previous["dated"]:
        rate = schedule["rate"]
        target, bridge = charge(rate*(170+128)), charge(rate*(165+128))
        bridge_required = True
        attempts = {}
        for observed in schedule["attempts"]:
            rank = observed["rank"]
            check(rank not in attempts and rank in (1,2,3), "Dated attempt order")
            target_reserve = PRINCIPAL+2*leg+target
            new_reserve = target_reserve+int(bridge_required)*bridge
            fits = new_reserve<=cap
            my = dict(target=target, bridge_if_new=bridge, bridge_needed=bridge_required, rank=rank,
                      reserve=new_reserve, estimate_fits=fits, target_only_reserve=target_reserve)
            check(my==observed,"Dated receipt does not reconcile")
            if rate==2575:
                december[rank] = new_reserve-PRINCIPAL-2*leg
            attempts[rank] = new_reserve
            if fits:
                bridge_required = False
        check(len(attempts)==3 and schedule["provisional_admitted"]==0 and
              sum(amount<=cap for amount in attempts.values())==schedule["hypothetical_fits"],
              "Contradictory account assumption")
        charges[str(rate)] = dict(target=target, bridge=bridge, exact_reserve=attempts,
                                  target_only=target_reserve, initial_with_both=target_reserve+bridge)
    return dict(mark_micro=price, network_leg=leg, provisional_minimum=MINIMUM[window],
                provisional_full=PRINCIPAL+charge(5_050_000), dated_costs=charges), december


def intervals(passing):
    ends = []
    for step in sorted(passing):
        if ends and step==ends[-1][1]+1:
            ends[-1][1]=step
        else:
            ends.append([step,step])
    return ends


def read_grid(window, gas):
    sets = {(r,case):{} for r in (1,2,3) for case in TREATMENTS}
    with gzip.open(grid_path(window),"rt",encoding="utf-8-sig",newline="") as src:
        rows = csv.reader(src)
        check(tuple(next(rows))==FIELDS,"Header changed")
        for row in rows:
            sample, rank, state, cut, tag, gross, net = row
            key = (int(rank),state)
            step = int(cut)
            check(sample==window and key in sets and step in STEPS and step not in sets[key],
                  "Duplicate or invalid grid point")
            check(tag in STATES,"Unknown price status")
            if tag=="priced":
                check(gross==str(int(gross)) and net==str(int(net)) and int(gross)>0 and
                      int(gross)-int(net)==2*gas,"Network deduction or integer mismatch")
                sets[key][step] = (tag,int(gross),int(net))
            else:
                check(gross==net=="","A failed price has a cash value")
                sets[key][step] = (tag,None,None)
    check(all(set(g)==STEPS for g in sets.values()),"Incomplete grid")
    return sets


def validate_anchors(previous, sets, december, leg):
    hits = set()
    for ref in previous["immediate"]:
        rank, cut = ref["rank"], ref["haircut_bps"]
        check(cut in (75,150) and ref["minimum"]==FLOOR+2*leg,"Wrong historical threshold")
        for state in TREATMENTS:
            key = rank,state,cut
            check(key not in hits,"Duplicate historical anchor")
            hits.add(key)
            tag,gross,net = sets[(rank,state)][cut]
            check(tag=="priced","Missing anchor")
            expected = dict(state=tag, receipt=gross, reuse_change=net-PRINCIPAL,
                            december_change=net-PRINCIPAL-december[rank],
                            meets_floor=net>=FLOOR, meets_rounded=gross>=ref["rounded_screen"])
            check(expected==ref[state],"Historical anchor differs")
    check(len(hits)==12,"Missing historical rank")
    return len(hits)


def summarize(grid, leg):
    priced = {k:v[2] for k,v in grid.items() if v[0]=="priced"}
    passing = {k for k,v in priced.items() if v>=FLOOR}
    top = max(passing,default=None)
    gains = sum(v>PRINCIPAL for v in priced.values())
    flats = sum(v==PRINCIPAL for v in priced.values())
    increases = [i for i in sorted(priced) if i-1 in priced and priced[i]>priced[i-1]]
    points = {0,65,75,150}
    if top is not None:
        points.update({top,top+1} & STEPS)
    snapshots = {i:dict(status=grid[i][0], net=grid[i][2],
                        vs_floor=priced[i]-FLOOR if i in priced else None) for i in sorted(points)}
    decomposition = None
    if 0 in priced and 75 in priced:
        venue = PRINCIPAL-grid[0][1]
        change = grid[0][1]-grid[75][1]
        missing = venue+change+leg*2-(PRINCIPAL-FLOOR)
        check(missing==FLOOR-priced[75],"Unbalanced attribution")
        decomposition = dict(venue_and_rounding=venue, both_conversions=change,
                             network=leg*2, shortfall=missing)
    details = dict(status=Counter(row[0] for row in grid.values()), pass_count=len(passing),
                   intervals=intervals(passing), highest_passing_bps=top, neighboring_increases=len(increases),
                   best_amount=max(priced.values(),default=None), positive=gains, break_even=flats,
                   negative=len(priced)-gains-flats, samples=snapshots, at_75=decomposition)
    return details,passing


def audit():
    check(digest(PAST)==PAST_SHA and digest(HERE/"Seal.json")==SEAL_SHA,"Changed published sources")
    frozen = json.loads((HERE/"Seal.json").read_bytes())
    check(all(digest(HERE/n)==h for n,h in frozen["hashes"].items()),"Frozen implementation changed")
    inputs = [HERE/"Seal.json", PAST, Path(__file__), HERE/"Grid-plan.md", *(grid_path(w) for w in MINIMUM)]
    digests = {p.name:digest(p) for p in inputs}
    previous = json.loads(PAST.read_bytes())["results"]
    windows = {}
    tally = Counter()
    all_pass = STEPS.copy()
    anchors = 0
    outcomes = []
    for sample in MINIMUM:
        charges, december = funding(sample, previous[sample])
        network = charges["network_leg"]
        tables = read_grid(sample,network)
        anchors += validate_anchors(previous[sample], tables, december, network)
        reviews = {}
        for (rank,case),grid in tables.items():
            details, passing = summarize(grid,network)
            reviews[f"{rank}_{case}"] = details
            all_pass.intersection_update(passing)
            outcomes.append(passing)
            tally.update(details["status"])
        windows[sample] = dict(funding=charges, reviews=reviews)
    check({p.name:digest(p) for p in inputs}==digests,"An input changed while verifying")
    boundary = max(all_pass,default=None)
    examples = {0,65,75,150}
    if boundary is not None:
        examples.update({boundary,boundary+1} & STEPS)
    return dict(currency="micro-USDC", source_sha256=digests, total_grid_points=sum(tally.values()),
                status=tally, anchors=anchors, dated_attempts=12, common_intervals=intervals(all_pass),
                common_last=boundary, modeled_pass_counts_out_of_12={k:sum(k in s for s in outcomes)
                    for k in sorted(examples)}, windows=windows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--record",type=int)
    parser.add_argument("--verify",type=int)
    args = parser.parse_args()
    report = audit()
    rendered = json.dumps(report, sort_keys=True, indent=2)+"\n"
    if args.record is not None:
        with (HERE/f"Review-{args.record}.json").open("x",encoding="utf-8",newline="\n") as file:
            file.write(rendered)
    if args.verify is not None:
        if (HERE/f"Review-{args.verify}.json").read_text(encoding="utf-8")!=rendered:
            raise ValueError("Verification differs from saved review")
    print({k:v for k,v in report.items() if k not in ("windows","source_sha256")})
    for name, sample in report["windows"].items():
        for key,item in sample["reviews"].items():
            print(name,key,item["intervals"],item["status"],item["at_75"],item["neighboring_increases"])
