"""Independent fixed-point audit. One USD = 10^11 ticks, one micro-USDC = 100,000 ticks at par."""
import argparse
import json
from decimal import Decimal
import gzip
from evidence import HERE, encode, extract, sha, require

PIN="c25a1b7596e59144378a6719d8255753e52b4f0457bfa8d23f6ef1db6edfeab3"
U=100_000
T=620_000
CAP=800_000
FEE=50_000
SOL=6129  # cents per SOL and USD ticks per lamport
RESERVE=5_000_000
RATE=(754_475,767_350)
RENT=[0,RATE[0],RATE[1],RATE[0]*2,sum(RATE)]


def usd(ticks):
    return format(Decimal(ticks)/Decimal(U*1_000_000),"f")


def ceil(x,u=U):
    return -(-x//u)


def opening(p,deposit,mark=SOL,charge=FEE):
    # LHS = 100 times the margin at the most favorable 97% mark.
    return 12*p*U-(85*deposit+185*charge)*mark


def min_principal(deposit,mark):
    return (85*deposit+185*FEE)*mark//(12*U)+1


def fit(target,mark,token,cap):
    provisional=(cap*U-mark*(FEE+RESERVE))//U
    if provisional<420000:
        return None,None
    if provisional>=target:
        return target,target
    return provisional,min(target,(cap*U-mark*(FEE+RATE[0]+token))//U)


def limits(p,deposit,mark):
    fee=mark*FEE
    debit=p*U+deposit*mark+fee
    # Exact charge and separately upward-rounded screening allowance.
    return dict(debit=usd(debit),
        immediate_exact=ceil(95*p*U//100+2*fee),
        immediate_screen=ceil(95*p*U//100)+200*ceil(fee,100*U),
        stop_strict_min=(85*debit+100*fee)//(100*U)+1,
        break_even_trading=ceil(p*U+2*fee),
        cash_nonnegative=ceil(debit+fee),
        cash_positive=(debit+fee)//U+1)


def audit_prior(z):
    grid=z["grid"]
    require(grid["rents"]==list(RATE) and grid["source"]==["ok","ok"],"verified rent")
    require((grid["limit"],grid["minimum"],grid["fee_cap"])==(820000,420000,FEE),"earlier caps")
    seen=set()
    for x in grid["grid"]:
        q=int(Decimal(x["mark"])*100)
        target=x["plan"]
        charge=dict(zip((165,170),RATE))[x["token"]]
        seen.add((target,q,x["token"]))
        initial,p=fit(target,q,charge,820000)
        require((initial,p)==(x["initial"],x["principal"]) and x["blocked"]==(p is None),"earlier fit")
        require(x["screen_per_side"]==100*ceil(FEE*q,100*U),"screen")
        if p is None:
            require(not x["models"],"blocked")
            continue
        for dep,model in zip((0,charge,charge+RATE[0]),x["models"],strict=True):
            k=limits(p,dep,q)
            require(model["storage"]==dep and model["min_p_at_cap"]==min_principal(dep,q),"deposits")
            require(model["opening_sub"]==p*U+(FEE+dep)*q,"basis")
            require((opening(p,dep,q)>0)==model["stop_at_cap"],"stop")
            require((x["min_back_at_cap"],x["min_back_at_screen"])==(k["immediate_exact"],k["immediate_screen"]),"95%")
    require(len(seen)==len(grid["grid"])==42,"grid cells")
    old=z["original"]
    orig=limits(723662,sum(RATE),SOL)
    require(orig["debit"]==old["opening_debit_usd"] and
            orig["stop_strict_min"]==old["minimum_net_exit_above_stop_micro_before_exit_fee"] and
            orig["immediate_exact"]==old["minimum_immediate_gross_micro_gap_test"],"earlier cost")
    return orig


def boundary(dep):
    # The fixed target fits at these prices even after preserving both-account sizing.
    token=RATE[0] if dep in (RATE[0],2*RATE[0]) else RATE[1]
    def eligible(q):
        return (fit(T,q,token,CAP)[1]==T and opening(T,dep,q)>0 and (T-CAP)*U+(dep+FEE)*q<=0)
    last=min((CAP-420000)*U//(RESERVE+FEE), (CAP-T)*U//(RATE[0]+token+FEE),
             (12*T*U-1)//(85*dep+185*FEE))
    require(eligible(last) and not eligible(last+1),"last SOL cent")
    return last


def calculate(z):
    prev=audit_prior(z)
    x=z["ray"]
    require(x["asset"]=="RAY" and x["principal"]==T and x["paired"] is True and x["same_labels"] is False,
            "quote identity")
    require(x["lot"]==459387 and x["first_end"]<x["last_end"],"quote timing")
    d=(12*T*U-185*FEE*SOL-1)//(85*SOL)
    require(opening(T,d)>0>=opening(T,d+1),"max storage boundary")
    cases=[]
    for dep in RENT:
        test=limits(T,dep,SOL)
        cases.append(dict(deposit_lamports=dep,
                        margin_usd=usd(Decimal(opening(T,dep))/100),
                        margin_no_fees_usd=usd(Decimal(opening(T,dep,charge=0))/100),
                        principal_needed=min_principal(dep,SOL),
                        last_sol_cents=boundary(dep),**test))
    ray=dict(lot=x["lot"],same_venue_labels=x["same_labels"],immediate_min=x["first"],
             later_min=x["last"],later_stated=x["later_stated"],
             min_shortfall_free=T-x["last"],stated_shortfall_free=T-x["later_stated"],
             min_shortfall_at_cap=cases[0]["break_even_trading"]-x["last"],
             stated_shortfall_at_cap=cases[0]["break_even_trading"]-x["later_stated"])
    return dict(prior_42_cells=True,prior_both_new=prev,max_optimistic_deposit_lamports=d,
                fixed_principal=T,exact_fee_per_side_usd=usd(FEE*SOL),
                eight_dollar_cases=cases,ray=ray,source_hashes=z["reports"])


def source(originals=False):
    raw=(HERE/"frozen.json").read_bytes()
    require(sha(raw)==PIN,"seal")
    pins=json.loads(raw)
    data=gzip.decompress((HERE/"evidence.gz").read_bytes())
    require(sha(data)==pins["projection"] and sha((HERE/"Plan.md").read_bytes())==pins["spec"] and
            sha((HERE/"evidence.py").read_bytes())==pins["code"],"evidence")
    if originals:
        require(encode(extract())==data,"public sources changed")
    return json.loads(data)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--write",action="store_true")
    parser.add_argument("--originals",action="store_true")
    args=parser.parse_args()
    report=calculate(source(args.originals))
    target=HERE/"audit.json"
    body=(json.dumps(report,indent=2)+"\n").encode()
    if args.write and not target.exists():
        with target.open("xb") as f:
            f.write(body)
    require(target.read_bytes()==body,"different result")
    print("Rechecked 42 prior sizing cases, five current illustrations and one paired quote.")
