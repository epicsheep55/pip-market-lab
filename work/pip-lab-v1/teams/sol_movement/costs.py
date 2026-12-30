"""Synthetic upper bounds on setup costs. No live code or sockets."""
import csv
from fractions import Fraction as Q
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from math import floor, ceil
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLAN = "9d552f2fa9f3b6cffafc8df2e3d12495cfaf4577ca95c79cecaa4a2e3b388e25"
if not __debug__:
    raise RuntimeError("Assertions must remain active")
assert sha256((HERE/"CostPlan.md").read_bytes()).hexdigest() == PLAN
LOW, HIGH = 420000,820000
SELL, RATE, MICRO = 50000, Q(60,10**9), Q(1,10**6)
FEES = (50000,21000,1)
CAP = Q(82,100)


def new_account(width):
    return 2575*(128+width) if width else 0


def limits(fee, principal):
    q = principal*MICRO
    # A whole lamport at an exact strict boundary is unavailable.
    cap_room = floor((CAP-q)/RATE) - fee
    stop_room = ceil(((Q(12,100)*q-SELL*RATE)/Q(85,100))/RATE)-1-fee
    assert q-(fee+SELL)*RATE >= Q(95,100)*q
    return min(cap_room,stop_room)


def outcome(fee, principal, costs):
    q = principal*MICRO
    debit = q+(fee+costs)*RATE
    mark = Q(97,100)*q-SELL*RATE
    assert q-(fee+SELL)*RATE >= Q(95,100)*q
    fits = debit<=CAP
    clear = mark>Q(85,100)*debit
    assert (fits and clear) == (costs<=limits(fee,principal))
    return int(fits),int(clear),int(fits and clear)


def bound(fee):
    # Financial feasibility increases then decreases around the crossing
    # of the two continuous limits. Check both neighboring settlement units.
    crossing = (Q(85,100)*CAP+SELL*RATE)/Q(97,100)/MICRO
    nearby = [floor(crossing),ceil(crossing)]
    maximum = max(limits(fee,p) for p in nearby)
    # Independent enumeration in nanodollars for every possible principal.
    best,first,last=-1,None,None
    for p in range(LOW,HIGH+1):
        q = 1000*p
        cap_max = (820000000-q-60*fee)//60
        hard_max = (97*q-100*60*50000-85*(q+fee*60)-1)//(85*60)
        total=min(cap_max,hard_max)
        if total>best:
            best,first,last=total,p,p
        elif total==best:
            last=p
    assert maximum==best
    for principal in (first,last):
        assert outcome(fee,principal,maximum)[2]
        assert not outcome(fee,principal,maximum+1)[2]
    return dict(entry_fee=fee, crossing_micro=str(crossing), maximum_setup_lamports=maximum,
                first_optimal_micro=first, last_optimal_micro=last,
                maximum_setup_usd=f"{float(maximum*RATE):.8f}", checked_micro_sizes=HIGH-LOW+1)


def size(plan,width):
    provisional=floor((CAP-(5000000+50000)*RATE)/MICRO)
    assert provisional>=LOW
    pair = new_account(width)+new_account(165)
    return min(plan, floor((CAP-(pair+50000)*RATE)/MICRO)) if provisional<plan else plan


def output(name,data):
    path=HERE/name
    if path.exists():
        assert path.read_bytes()==data
    else:
        with path.open("xb") as handle:
            handle.write(data)
    print(name,sha256(data).hexdigest())


def main():
    assert new_account(165)==754475 and new_account(170)==767350
    bounds={f:bound(f) for f in FEES}
    rows=[]
    for fee, width, who, tracker, extension in product(
        FEES,(165,170),("neither","target","bridge","both"),(0,90,128,160,256),(0,14)):
        target_charge=new_account(width) if who in ("target","both") else 0
        bridge_charge=new_account(165) if who in ("bridge","both") else 0
        standard=target_charge+bridge_charge
        extra=new_account(tracker)+2575*extension
        total=standard+extra
        bound_room=bounds[fee]["maximum_setup_lamports"]-total
        assert bool(outcome(fee,bounds[fee]["first_optimal_micro"],total)[2])==(bound_room>=0)
        for plan in (420000,620000,820000):
            q=size(plan,width)
            fits,clear,possible=outcome(fee,q,total)
            rows.append(dict(entry_fee=fee,target_bytes=width,new_accounts=who,
                             hypothetical_tracker_bytes=tracker,hypothetical_pool_bytes_added=extension,
                             standard_setup=standard,hypothetical_extra=extra,total_setup=total,
                             remaining_at_any_size_bound=bound_room,
                             plan_micro=plan,actual_sized_micro=q,entry_cap_fits=fits,
                             strict_mark_clears=clear,financial_bounds_only=possible,
                             remaining_at_sized_bound=limits(fee,q)-total,
                             native_residual_if_only_extra_differs=-extra))
    assert len(rows)==720
    sheet=StringIO(newline="")
    writer=csv.DictWriter(sheet,fieldnames=list(rows[0]),lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    csvbytes=sheet.getvalue().encode("ascii")
    report=dict(scope=PLAN,script=sha256(Path(__file__).read_bytes()).hexdigest(),
                records=len(rows), exhaustive_checks=sum(b["checked_micro_sizes"] for b in bounds.values()),
                bounds=list(bounds.values()),charges={str(n):new_account(n) for n in (0,90,128,160,165,170,256)},
                incremental_pool_14=2575*14,scenarios_sha256=sha256(csvbytes).hexdigest())
    print(report["bounds"])
    output("Scenarios.csv",csvbytes)
    output("CostBounds.json",(json.dumps(report,indent=2)+"\n").encode("ascii"))


if __name__=="__main__":
    main()
