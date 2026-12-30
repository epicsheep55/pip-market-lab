"""Static and integer PIP-78/PIP-70 challenge. No application imports or data."""
from collections import Counter
from decimal import Decimal as D
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
STAGED = LAB/"entry_clock"/"boundary3"/"scratch"
U, FLOOR, CAP, FEE = 1_000_000,420_000,820_000,50_000


def verify_sources():
    checks = {
        "agents/trade.py": {29:'"0.075"',34:'ROUND_DOWN',47:'ROUND_CEILING',
                           73:'(debit - gas) * factor ** 2 - gas',81:'gap <= 5'},
        "agents/proof.py": {69:'<= 12',74:'c.entry_quote_raw',99:'p.gas_usd',114:'Decimal(".95")'},
        "agents/strength.py": {14:'REQUIRED = frozenset',168:'REQUIRED <='},
        "agents/risk.py": {85:'route_risk'},
        "core/voting_engine.py": {44:'yes >= APPROVALS',96:'qualified(d)',97:'not ctx.reference_only'},
        "core/models.py": {17:'APPROVALS = 10',20:'SWAP_FEE_PCT = 0.30',21:'MAX_SLIPPAGE_PCT = 1.0'},
        "core/pipeline.py": {785:'qualified(decision)',809:'Voter pool recovering'},
        "core/limits.py": {46:'ROUND_CEILING',47:'ROUND_DOWN'},
        "live/admission.py": {186:'FEE_CAP + RENT_CAP',188:'FEE_CAP + rent',246:'Awaiting wallet checks',
                              266:'estimated_round_trip_ok',274:'rent=reservation',
                              276:'estimated_round_trip_ok',330:'D("1.03")',373:'3 * FEE_CAP',
                              393:'fee + FEE_CAP',395:'order.price',396:'D(".97")',398:'> cost * D(".85")'},
        "live/session.py": {390:'self.book.exits',418:'-r["yes"]',423:'return await entry_for'},
        "live/exchange.py": {24:'SLIPPAGE = 75',80:'ata_size(TOKEN_PROGRAM)',245:'route.minimum',
                            260:'await preflight',265:'check_debit'},
        "live/preflight.py": {32:'FEE_CAP = 50_000',33:'RENT_CAP = 5_000_000',
                             303:'sum(rents[size]',328:'== sol - rent - cost'},
        "live/routes.py": {365:'(10000 - slippage_bps) + 9999'},
        "live/tokens.py": {29:'SPL_SIZE = 165',50:'mint in (USDC, WSOL)'},
    }
    out = {}
    for relative,anchors in checks.items():
        blob = (STAGED/relative).read_bytes()
        lines = blob.decode("utf-8-sig").splitlines()
        for line,fragment in anchors.items():
            assert fragment in lines[line-1], (relative, line)
        out[relative] = dict(sha256=sha256(blob).hexdigest(), lines=list(anchors))
    for name in ["first_cost/Plan.md","screen_size/Plan.md"]:
        out[name] = dict(sha256=sha256((LAB/name).read_bytes()).hexdigest())
    return out


def ceil_div(n,d):
    return -(-n//d)


def charge(size):
    return (128+size)*2575 if size else 0


def row(sol,plan,width,count,tracker):
    # One microdollar is 1,000 nanodollars. All monetary values below are integers.
    pair = charge(width)+charge(165)
    sizing_max = (CAP*1000 - sol*(FEE+5_000_000))//1000
    assert sizing_max >= FLOOR
    measured = (CAP*1000 - sol*(FEE+pair))//1000
    selected = min(plan,measured) if sizing_max < plan else plan
    owner = (0,charge(width),pair)[count]
    x = sol*(FEE+owner+charge(tracker))
    y = sol*FEE
    # Solve each constraint for the smallest whole microdollar, before the plan cap.
    mark_floor = (85*x+100*y)//12000+1
    return_floor = ceil_div(2*y*100,5*1000)
    low = max(mark_floor,return_floor,FLOOR)
    high = (CAP*1000-x)//1000

    def fits(p):
        gross = 1000*p
        return (FLOOR<=p and gross+x <= CAP*1000 and
                97*gross-100*y>85*(gross+x) and
                100*(gross-2*y)>=95*gross)

    for test in (low-1,low,low+1,high-1,high,high+1,selected,plan):
        assert fits(test) == (low<=test<=high)
    outcome = ("proposed" if fits(plan) else
               "smaller" if low<=min(high,plan) else "none")
    selected_fits = fits(selected)
    if tracker==0:
        assert (outcome != "none")==selected_fits
    return dict(sol=sol,proposal_micro=plan,target_bytes=width,new_accounts=count,
                extra_bytes=tracker,initial_max_micro=sizing_max,measured_max_micro=measured,
                chosen_micro=selected,low_micro=low,high_micro=high,any_size=outcome,
                chosen_fits_assumed_charges=selected_fits,
                unexpected_extra_debit_blocked=tracker!=0)


def rounded_fee(sol):
    return ceil_div(sol*FEE,100000)*100


def price_examples():
    # Synthetic six-decimal units. No network, route object, app code or transaction.
    p = 725690
    debit_nano = p*1000 + 60*(FEE+charge(170)+charge(165))
    assert debit_nano == 819999500
    first_reverse = ceil_div(95*p,100) + 6000
    first_mark = (85*debit_nano+100*60*FEE)//100000 + 1
    assert (first_reverse,first_mark) == (695406,700000)
    examples=[]
    for current_cents,buy,gross,block in [(100,710000,702770,"reverse"),
                                          (103,703000,716000,"minimum_lot_at_scan")]:
        b = ceil_div(buy*9925,10000)
        r = ceil_div(gross*9925,10000)
        assert 97<=current_cents<=103
        assert 97*p<=b*current_cents and buy*current_cents<=103*p
        assert 97*b*current_cents<=r*10000 and gross*10000<=103*b*current_cents
        assert r>=first_reverse and 97*p>=100*first_mark
        # The original scan mark was $1 per unit. Only one component fails.
        assert (r<first_mark)==(block=="reverse")
        assert (b<first_mark)==(block=="minimum_lot_at_scan")
        examples.append(dict(scan_cents=100,fresh_cents=current_cents,
            token_quote=buy,token_minimum=b,reverse_quote_micro=gross,
            reverse_minimum_micro=r,blocking_component=block))
    return dict(principal_micro=p,opening_debit_nano=debit_nano,
        first_reverse_micro=first_reverse,first_whole_mark_micro=first_mark,
        illustrative_only=examples)


def run():
    synthetic = [row(*x) for x in product((45,60,75),(420000,620000,820000),(165,170),
                                           (0,1,2),(0,90,160))]
    counts=Counter((x["extra_bytes"],x["any_size"]) for x in synthetic)
    exceptions=[x for x in synthetic if x["any_size"]!="none" and not x["chosen_fits_assumed_charges"]]
    assert len(synthetic)==162 and len(exceptions)==2
    assert all(x["sol"]==45 and x["new_accounts"]==2 and x["extra_bytes"]==90 and
               x["proposal_micro"]==820000 for x in exceptions)
    assert [rounded_fee(s) for s in (45,60,75)] == [2300,3000,3800]
    # The default estimator is weakest at the smallest principal, highest valid
    # slippage and largest rounded gas. Keep the percent calculation unrounded.
    factor = D(".997")*D(".99")
    gap = D(100)*(1-((FLOOR-3800)*factor**2-3800)/FLOOR)
    assert D("4.36338") < gap < D("4.36339") < 5
    x = 620000
    exact, scanner = 95*x//100+4500,95*x//100+2*rounded_fee(45)
    assert exact<=593550<scanner
    return dict(sources=verify_sources(),rows=synthetic,
        by_extra_bytes={k:{label:counts[k,label] for label in ("none","smaller","proposed")}
                        for k in (0,90,160)},exceptions=exceptions,
        largest_default_estimate_loss_pct=str(gap),
        first_return_45_micro=dict(exact=exact,scanner=scanner,example=593550),
        price_cases=price_examples(),observed_trades=0)


if __name__ == "__main__":
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and
            sys.dont_write_bytecode and sys.version_info[:2]==(3,12)):
        raise SystemExit("Use Python 3.12 -I -S -B")
    result = run()
    blob=(json.dumps(result,indent=2,sort_keys=True)+"\n").encode()
    if sys.argv[1:]==["--record"]:
        (HERE/"proof.json").write_bytes(blob)
    assert (HERE/"proof.json").read_bytes()==blob
    print("Static lines",sum(len(x.get("lines",())) for x in result["sources"].values()))
    print(result["by_extra_bytes"])
    print(result["price_cases"])
