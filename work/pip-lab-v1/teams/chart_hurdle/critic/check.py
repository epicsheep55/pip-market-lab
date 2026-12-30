"""PIP-110 independent proof using fixed artificial inputs only."""
import json
import sys
from fractions import Fraction as Q
from hashlib import sha256
from math import ceil, floor
from pathlib import Path


HERE = Path(__file__).resolve().parent
MINIMUM = 420000
LIMIT = 820000
RATIO = Q(1007,1000)
FACTORS = {"marks":Q(1),"bands":Q(103,100)**2,"drift":Q(103,100)**2/Q(97,100)}
FEE = Q(50_000*60,1000)
SIZES = (0,298,516,591,809)


def usd(micro):
    if micro is None:
        return None
    nano = 1000*micro
    assert int(nano) == nano
    return ("-" if nano < 0 else "") + f"{abs(int(nano))//10**9}.{abs(int(nano))%10**9:09}"


def rational(size,name):
    s = Q(2575*size*60,1000)
    m = FACTORS[name]
    k = m*RATIO
    assert k>1
    cap = floor(LIMIT-s-FEE)
    mark = floor((85*(s+FEE)+100*FEE)/12)+1
    reverse = ceil(2*FEE/Q(5,100))
    # With integer P, floor(kP)-P equals floor((k-1)P).
    gain_needed = floor(s+2*FEE)+1
    first_profit = ceil(gain_needed/(k-1))
    low = max(MINIMUM,mark,reverse,first_profit)
    opening = max(MINIMUM,mark,reverse)
    assert cap+s+FEE<=LIMIT<cap+1+s+FEE
    assert 12*(mark-1)<=85*(s+FEE)+100*FEE<12*mark
    assert 5*(reverse-1)<200*FEE<=5*reverse
    assert floor(k*(first_profit-1))<=first_profit-1+s+2*FEE
    assert floor(k*first_profit)>first_profit+s+2*FEE

    def point(p):
        gross = floor(p*k)
        net = gross-p-s-2*FEE
        room = MINIMUM<=p<=cap and 97*p>85*(p+s+FEE)+100*FEE and p>=Q(95,100)*p+2*FEE
        assert (room and net>0)==(low<=p<=cap)
        return dict(principal_micro=p, gross_micro=gross,net_usd=usd(net),
                    opening_room=room,all_numeric_tests=room and net>0)

    inspected=sorted({n+step for n in (cap,low,first_profit,mark,reverse) for step in (-1,0,1)})
    possible=low<=cap
    threshold=Q(cap+gain_needed,cap)/m if opening<=cap else None
    if threshold is not None:
        assert floor(cap*threshold*m)>cap+s+2*FEE
        assert floor(cap*threshold*m-Q(1,10**12))<=cap+s+2*FEE
    return dict(total_bytes=size,mode=name,setup_usd=usd(s),effective_ratio=str(k),
        cap_micro=cap,opening_minimum_micro=opening,first_profit_micro_before_cap=first_profit,
        minimum_chart_ratio_at_cap=str(threshold) if threshold is not None else None,
        first_valid_principal=low if possible else None, last_valid_principal=cap if possible else None,
        count_principals=max(0,cap-low+1),count_proposals=(LIMIT-low+1 if possible else 0),
        best_valid_opening_net_usd=point(cap)["net_usd"] if opening<=cap else None,
        checks_including_out_of_domain_neighbors=[point(p) for p in inspected])


def exhaust(result):
    # Independently rescale to half-microdollars. Every principal is also
    # a proposal. A qualifying earlier principal remains available thereafter.
    # The ratio constants below are whole integers on unrelated scales.
    size=result["total_bytes"]
    setup2=309*size
    top,bottom={"marks":(1007,1000),"bands":(1007*10609,10_000_000),
                "drift":(1007*10609,9_700_000)}[result["mode"]]
    first=last=None
    valid=proposals=0
    prev_gain=None
    best=None
    for p in range(420000,820001):
        opening2=2*p+setup2+6000
        eligible=(opening2<=1640000 and 194*p>85*opening2+600000 and
                  100*p>=95*p+600000)
        gross2=2*(top*p//bottom)
        net2=gross2-opening2-6000
        if prev_gain is not None:
            assert 0<=net2-prev_gain<=2
        prev_gain=net2
        if eligible:
            if best is None or net2>best:
                best=net2
            if net2>0:
                if first is None:
                    first=p
                last=p
                valid+=1
        if first is not None:
            proposals+=1
    assert result["first_valid_principal"]==first and result["last_valid_principal"]==last
    assert result["count_principals"]==valid and result["count_proposals"]==proposals
    assert result["best_valid_opening_net_usd"]==usd(Q(best,2) if best is not None else None)
    return 400001


def quote_counterexample():
    # A hypothetical token has six decimals and a $1 mark. Both favorable
    # endpoints are maxima, never assumed actual prices. No additional charge.
    p=761669
    costs=46041+6000
    scalar=floor(p*FACTORS["bands"]*RATIO)
    first=floor(p*Q(103,100))
    two_stage=floor(first*RATIO*Q(103,100))
    assert (scalar,first,two_stage)==(813711,784519,813710)
    assert scalar-p-costs==1 and two_stage-p-costs==0
    assert floor((p-1)*FACTORS["bands"]*RATIO)-(p-1)-costs==0
    assert floor((p+1)*FACTORS["bands"]*RATIO)-(p+1)-costs==1
    # Only a separately known receipt could be compared with the cost.
    # No simulation outcome supplies such a receipt.
    def actual_net(receipt):
        return None if receipt is None else receipt-p-costs
    assert actual_net(None) is None and actual_net(0)==-813710
    assert actual_net(two_stage)==0 and actual_net(scalar)==1
    return dict(principal_micro=p,threshold_micro=p+costs,scalar_gross_micro=scalar,
                whole_atoms=first,whole_lot_gross_micro=two_stage,observed_net=actual_net(None))


def verify():
    results=[rational(b,n) for b in SIZES for n in FACTORS]
    count=sum(exhaust(r) for r in results)
    assert count==6000015
    assert sum(bool(r["count_principals"]) for r in results)==4
    assert all(not r["count_principals"] for r in results if r["mode"]=="marks")
    return dict(principal_checks=count,proposal_checks_on_same_grid=count,observed_trades=0,
                cases=results,rounding_challenge=quote_counterexample())


if __name__=="__main__":
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and
            sys.dont_write_bytecode and sys.version_info[:2]==(3,12)):
        raise SystemExit("Use Python 3.12 -I -S -B")
    result=verify()
    encoded=(json.dumps(result,indent=2,sort_keys=True)+"\n").encode()
    if sys.argv[1:]==["--record"]:
        (HERE/"proof.json").write_bytes(encoded)
    assert (HERE/"proof.json").read_bytes()==encoded
    print("Verified",result["principal_checks"],"principal checks and their cumulative proposal results.")
    print("SHA-256",sha256(encoded).hexdigest())
