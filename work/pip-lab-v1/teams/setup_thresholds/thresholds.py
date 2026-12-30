"""Scalar-only synthetic first-entry study. Read staged Python as text, never import it."""
import csv
from collections import Counter
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR, getcontext
from hashlib import sha256
import io
import itertools
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
BASE=HERE.parents[1]
SRC=BASE/"entry_clock"/"boundary3"/"scratch"
PLAN="016680b785b0619b136f8dfed93c21f7f01b82655476b88dc13648ec01bf3d82"
if not __debug__:
    raise RuntimeError("Assertions required")
getcontext().prec=80
F=50000
LOW=420000
CAP=820000
BRIDGE=754475
RESERVE=5000000
PRICE=(45,60,75)
TARGET=(420000,620000,820000)
ROLES=("none","target","both","bridge")


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def verify_text():
    assert digest(HERE/"Plan.md")==PLAN
    sources={
        "core/limits.py":("ROUND_CEILING","ROUND_DOWN"),
        "core/models.py":("SWAP_FEE_PCT = 0.30","APPROVALS = 10"),
        "core/pipeline.py":("plan = make_plan(token, book)","return await enrich_quotes("),
        "core/voting_engine.py":("yes >= APPROVALS and not vetoes and not errors",),
        "agents/risk.py":("MIN_DEPTH = 25_000","route_risk(c, ctx.plan, ctx.now)"),
        "agents/strength.py":("REQUIRED = frozenset",),
        "agents/trade.py":('Decimal("0.00005")','cap_usd.quantize(Decimal(".0001"), rounding=ROUND_CEILING)',
                           "proceeds = (debit - gas) * factor ** 2 - gas"),
        "agents/proof.py":("QUOTE_TTL = 60","net < debit * Decimal(\".95\")"),
        "data/entry_quotes.py":("int(units)","exit_quote_at=back_at"),
        "data/route_preview.py":("SLIP = 75","validate_route_price("),
        "live/admission.py":("estimated_round_trip_ok(plan,","debit = _amount(plan.amount",
                             "(debit + 1)", "reservation = await rent_for",
                             "estimated_round_trip_ok(replace(plan", "book.can_enter(",
                             "GAS_RESERVE + 3 * FEE_CAP * count",
                             "debit * D(\".95\")","D(str(order.price)) / D(10)**decimals",
                             'net_exit > cost * D(".85")'),
        "live/book.py":("if value <= cost * D(\".85\")","INITIAL_GAS","_occupied"),
        "live/exchange.py":("SLIPPAGE = 75","_check_return_accounts(","reverse_minimum = reverse.minimum",
                            "prepared = await preflight(","check_debit(book"),
        "live/routes.py":("minimum == (out * (10000 - slippage_bps) + 9999) // 10000",),
        "live/preflight.py":("FEE_CAP = 50_000","RENT_CAP = 5_000_000","GAS_RESERVE = 1_000_000",
                            "== sol - rent - cost","Unexpected SOL movement"),
        "live/session.py":("self._reservation[1], time.time(), 30","checked.prepared.rent <= reserve"),
        "live/orders.py":("check_debit(book, order, checked.decimals","fresh(checked.started, now, 20)"),
    }
    pins={}
    for name, checks in sources.items():
        path=SRC/name
        src=path.read_text("utf8")
        indexes=[src.index(x) for x in checks]
        if name in ("live/admission.py","live/preflight.py","live/exchange.py"):
            assert indexes==sorted(indexes),name
        pins[name]=digest(path)
    for name in ("screen_size/Plan.md","screen_size/prices.py","first_cost/Plan.md","first_cost/bound.py"):
        pins[name]=digest(BASE/name)
    return pins


def ceildiv(x,y):
    return -(-x//y)


def deposit(n):
    return 2575*(n+128) if n else 0


def projected(sol,t,reserve):
    room=(CAP*1000-(F+reserve)*sol)//1000
    return min(room,t)


def upper(sol,t,rent):
    # Nanodollars. Independently find the feasible whole-micro interval.
    f=F*sol
    x=(F+rent)*sol
    lo=max(LOW,(85*x+100*f)//12000+1,ceildiv(200*f,5000))
    hi=min(t,(CAP*1000-x)//1000)
    state="impossible" if lo>hi else "smaller" if hi<t else "room"
    return lo,hi,state


def estimate(p,gas,slip):
    # Principal and gas in micro-USDC, slippage and fee in percent.
    factor=D(".997")*(1-D(str(slip))/100)
    remaining=(p-gas)*factor**2-gas
    gap=100*(p-remaining)/p
    assert (0<=gap<=5)==(p>=remaining>=D(".95")*p)
    return gap


def finance(sol,p,rent):
    f=F*sol
    cost=1000*p+(F+rent)*sol
    strict=85*cost+100*f
    strict_need=strict//100000+1
    recovery=ceildiv(95*p*1000+200*f,100000)
    assert (strict_need-1)*100000<=strict<strict_need*100000
    assert (recovery-1)*100000<95*p*1000+200*f<=recovery*100000
    cap=cost<=CAP*1000
    margin=97*1000*p-strict
    recovery_ok=recovery<=p
    flags=[]
    if not LOW<=p<=CAP: flags.append("size")
    if not cap: flags.append("cap")
    if not recovery_ok: flags.append("reverse")
    if margin<=0: flags.append("mark")
    return dict(cost_nano=cost, return95_micro=recovery, return_stop_micro=strict_need,
                strict_boundary_1e11=strict, ceiling_margin_1e11=margin,
                financial="+".join(flags) or "possible")


def reverse_quote(minimum):
    # Smallest whole quoted output giving the requested rounded-up minimum.
    quoted=((minimum-1)*10000)//9925+1
    assert ceildiv(quoted*9925,10000)==minimum
    return quoted


def mark_example(p,strict):
    # 6 decimals. Fresh price $1.03. Same minimum under vote prices $1.03 and $1.
    tokens=ceildiv(p*984,1030)
    buy=reverse_quote(tokens)
    back=ceildiv(p*975,1000)
    sale=reverse_quote(back)
    assert 97*p<=103*tokens and 103*buy<=103*p
    assert 97*103*tokens<=10000*back and 10000*sale<=103*103*tokens
    assert 100*back>=97*p
    vote_flat=(tokens*103*1000)>strict
    vote_shift=(tokens*100000)>strict
    return dict(buy_quote_atoms=buy,buy_min_atoms=tokens,reverse_quote_micro=sale,
                reverse_min_micro=back,minimum_lot_at_flat_ok=int(vote_flat),
                minimum_lot_after_drift_ok=int(vote_shift))


def rows_for(sol,w,who,b,t):
    d=deposit(w)
    extra=deposit(b)
    pair=d+BRIDGE
    actual=(d if who in ("target","both") else 0)+(BRIDGE if who in ("bridge","both") else 0)
    assert LOW*1000+(F+RESERVE)*sol<=CAP*1000
    first=projected(sol,t,RESERVE)
    measured=first<t
    p=projected(sol,t,pair) if measured else first
    loaded=projected(sol,t,pair+extra) if measured else first
    assert LOW<=first<=loaded<=p<=t and pair+extra<=RESERVE
    gas=ceildiv(F*sol,100000)*100
    public=ceildiv(95*t+200*gas,100)
    liquidity={420000:25000,620000:50000,820000:100000}[t]
    amount=t/1e6
    slip=round(100*amount/(liquidity/2+amount)+.10,5)
    lo,hi,state=upper(sol,t,actual+extra)
    allrows=[]
    for mode,q in (("copied_size",p),("fully_accounted",loaded),("provisional_control",first)):
        calc=finance(sol,q,actual+extra)
        example=mark_example(q,calc["strict_boundary_1e11"])
        possible=calc["financial"]=="possible"
        assert possible==(lo<=q<=hi)
        assert example["reverse_min_micro"]>=calc["return95_micro"]
        if possible:
            assert example["reverse_min_micro"]>=calc["return_stop_micro"]
            assert example["minimum_lot_at_flat_ok"]
        reserve=RESERVE if not measured or mode=="provisional_control" else pair+(extra if mode=="fully_accounted" else 0)
        reserved_match=actual+extra<=reserve
        first_entry_gas=1150000+F+actual+extra
        assert first_entry_gas<=10000000
        loss=estimate(q,gas,slip)
        loss_initial=estimate(t,gas,slip)
        worst=estimate(q,gas,1)
        assert 0<=loss<=worst<=5 and 0<=loss_initial<=5
        allrows.append(dict(group="control" if who=="bridge" else "main",sol=sol,
             target_bytes=w,new_accounts=who,tracker_bytes=b,proposal_micro=t,
             ordinary_lamports=actual,tracker_lamports=extra,initial_gas_micro=gas,
             public_return_min_micro=public,provisional_micro=first,
             measurement_triggered=int(measured),pair_lamports=pair,
             size_mode=mode,selected_micro=q,changed=int(q!=t),
             rent_reserved_lamports=reserve,charged_within_reservation=int(reserved_match),
             first_gas_needed_lamports=first_entry_gas,
             native_residual_lamports_if_unmodeled=-extra,
             projected_slip_pct=str(slip),screen_estimate_loss_pct=f"{loss_initial:.9f}",
             resized_estimate_loss_pct=f"{loss:.9f}",max_slip_estimate_loss_pct=f"{worst:.9f}",
             interval_low_micro=lo,interval_high_micro=hi,any_size=state,
             gross_reverse_precheck_micro=ceildiv(95*q,100),**calc,**example,
             drift_falsifies_maximum=int(possible and not example["minimum_lot_after_drift_ok"]),
             copied_policy=("unmodeled_SOL" if extra else calc["financial"]) if mode=="copied_size" else "control_only"))
    return allrows


def independent(r):
    # Sequential dollar arithmetic with explicit truncation. Recompute setup,
    # sizing, public threshold, final inequalities and the PIP-78 endpoint test.
    sol,nominal=r["sol"],D(r["proposal_micro"])/10**6
    price=D(sol)/10**9
    fee=price*50000
    gas=fee.quantize(D(".0001"),rounding=ROUND_CEILING)
    cut=lambda x:x.quantize(D(".000001"),rounding=ROUND_FLOOR)
    ceil=lambda x:int((x*10**6).to_integral_value(rounding=ROUND_CEILING))
    block={165:754475,170:767350}[r["target_bytes"]]
    extra={0:0,90:561350,160:741600}[r["tracker_bytes"]]
    base=dict(none=0,target=block,bridge=754475,both=block+754475)[r["new_accounts"]]
    initial=min(nominal,cut(D(".82")-fee-price*5000000))
    purchase=initial
    if initial+D(".000001")<=nominal and r["size_mode"]!="provisional_control":
        reserve=block+754475+(extra if r["size_mode"]=="fully_accounted" else 0)
        purchase=min(nominal,cut(D(".82")-fee-price*reserve))
    charged=fee+price*(base+extra)
    debit=purchase+charged
    strict=debit*D(".85")+fee
    assert initial*10**6==r["provisional_micro"] and purchase*10**6==r["selected_micro"]
    assert gas*10**6==r["initial_gas_micro"]
    assert ceil(nominal*D(".95")+2*gas)==r["public_return_min_micro"]
    assert ceil(purchase*D(".95")+2*fee)==r["return95_micro"]
    assert int(strict*10**6)+1==r["return_stop_micro"]
    assert (D(".97")*purchase-strict)*10**11==r["ceiling_margin_1e11"]
    assert debit*10**9==r["cost_nano"]
    chosen=min(nominal,cut(D(".82")-charged))
    verdict="room" if chosen==nominal else "smaller"
    if (chosen<D(".42") or chosen-2*fee<chosen*D(".95")
        or chosen*D(".97")-fee<=(chosen+charged)*D(".85")):
        verdict="impossible"
    assert verdict==r["any_size"]
    for q in [r["interval_low_micro"]-1,r["interval_low_micro"],r["interval_high_micro"],
              r["interval_high_micro"]+1,r["selected_micro"]]:
        p=D(q)/10**6
        acceptable=(D(".42")<=p<=nominal and p+charged<=D(".82") and p-2*fee>=D(".95")*p
                    and p*D(".97")-fee>(p+charged)*D(".85"))
        assert acceptable==(r["interval_low_micro"]<=q<=r["interval_high_micro"])
    for side in ("buy","reverse"):
        key="atoms" if side=="buy" else "micro"
        quoted=r[f"{side}_quote_{key}"]
        guaranteed=r[f"{side}_min_{key}"]
        assert ceil(D(quoted)*D(".9925")/10**6)==guaranteed
    y=D(r["buy_min_atoms"])/10**6
    assert (y>strict)==bool(r["minimum_lot_after_drift_ok"])
    assert (y*D("1.03")>strict)==bool(r["minimum_lot_at_flat_ok"])


def summary(rows):
    main=[r for r in rows if r["group"]=="main"]
    totals={}
    for b,mode in itertools.product((0,90,160),("copied_size","fully_accounted","provisional_control")):
        samples=[r for r in main if r["tracker_bytes"]==b and r["size_mode"]==mode]
        assert len(samples)==54
        totals[f"{b}_{mode}"]=dict(
            any_size=dict(Counter(r["any_size"] for r in samples)),
            financial=dict(Counter(r["financial"] for r in samples)),
            policy=dict(Counter(r["copied_policy"] for r in samples)),
            changed=sum(r["changed"] for r in samples),
            changed_possible=sum(r["financial"]=="possible" and r["changed"] for r in samples),
            defeats_favorable=sum(r["financial"]!="possible" and r["any_size"]!="impossible" for r in samples),
            drift_defeats=sum(r["drift_falsifies_maximum"] for r in samples),
            exceeds_reserved=sum(1-r["charged_within_reservation"] for r in samples))
    copied=[r for r in main if r["size_mode"]=="copied_size"]
    assert len(copied)==162
    cases=[{key:r[key] for key in ("sol","target_bytes","new_accounts","tracker_bytes","proposal_micro",
                 "interval_low_micro","interval_high_micro","selected_micro","financial","copied_policy")}
           for r in copied if r["financial"]!="possible" and r["any_size"]!="impossible"]
    scanner=[dict(sol=s,amount=t,initial=next(r["public_return_min_micro"] for r in copied
                    if r["sol"]==s and r["proposal_micro"]==t),
                  exact_same_size=finance(s,t,0)["return95_micro"]) for s,t in itertools.product(PRICE,TARGET)]
    return dict(main_counts=totals,favorable_discrepancies=cases,scanner=scanner,
                estimated_max_pct=max(r["max_slip_estimate_loss_pct"] for r in rows),
                worst_example_default_estimate=max(r["resized_estimate_loss_pct"] for r in rows),
                nominal_depth=sorted(set((r["proposal_micro"],r["projected_slip_pct"]) for r in rows)))


def save(name,data):
    path=HERE/name
    if path.exists():
        assert path.read_bytes()==data
    else:
        with path.open("xb") as f:
            f.write(data)
    print(name,sha256(data).hexdigest())


def main():
    pins=verify_text()
    rows=[]
    for group in itertools.product(PRICE,(165,170),ROLES,(0,90,160),TARGET):
        rows.extend(rows_for(*group))
    assert len(rows)==648
    for r in rows:
        independent(r)
    # Explicit one-micro tests for inclusive recovery versus strict mark, and
    # an exact one-lamport rejection even when the cent limit would allow it.
    assert estimate(420000,3800,1)<5
    assert finance(60,726463,1508950)["cost_nano"]==820000000
    assert finance(60,726463,1508950)["return_stop_micro"]==700001
    assert finance(60,726463,1508951)["financial"]=="cap"
    assert finance(45,620000,0)["return95_micro"]<=593550<593600
    assert finance(60,725690,1521825)["return95_micro"]<=697500<finance(60,725690,1521825)["return_stop_micro"]
    assert all(r["copied_policy"]=="unmodeled_SOL" for r in rows if r["tracker_bytes"] and r["size_mode"]=="copied_size")
    records=io.StringIO(newline="")
    writer=csv.DictWriter(records, fieldnames=list(rows[0]),lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    grid=records.getvalue().encode("ascii")
    evidence=dict(scope=PLAN,script=digest(Path(__file__)),source=pins,rows=len(rows),
                  grid_sha256=sha256(grid).hexdigest(),sequential_check_rows=len(rows),
                  python=list(sys.version_info[:2]),**summary(rows))
    save("Grid.csv",grid)
    save("Checks.json",(json.dumps(evidence,indent=2)+"\n").encode("ascii"))
    print(evidence["main_counts"])
    print(evidence["favorable_discrepancies"])


if __name__=="__main__":
    main()
