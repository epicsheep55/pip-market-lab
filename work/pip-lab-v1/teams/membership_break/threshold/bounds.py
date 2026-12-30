"""Cash constraints only. Unknown companies are not simulated."""
import csv, io, hashlib, sys, json
from pathlib import Path
from decimal import Decimal as D, getcontext
getcontext().prec = 42
OUT = Path(__file__).resolve().parent
LOT = OUT.parents[1]/"company_only/results/ChallengeLots.csv"
ACCOUNT = OUT.parent/"Accounts.csv"
digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
read = lambda p:list(csv.DictReader(io.StringIO(p.read_text(encoding="ascii"))))
assert __debug__ and sys.version_info[:2]==(3,12)
assert digest(LOT)=="d86f57a60551ef6bfcfb8d009f0c167f61b16d2cb4550deb7986b516ad50f05e"
assert digest(ACCOUNT)=="9b8e9968b0f88972095ffdeffec759d2b7e775eb828374790474e4f8972ea0fa"
to_percent=lambda x:100*(x-1)
cash,goal,eps = D("40000"),D("104000"),D("0.00001")
outputs=[]
frontier=[]
for cost, r in (("standard",D(".0005")),("stress",D(".002"))):
    lots = {x["ticker"]:x for x in read(LOT) if x["start"]=="2025-03" and x["strategy"]=="drift" and x["cost"]==cost}
    assert len(lots)==10 and all(x["buys"]==x["sales"]=="1" for x in lots.values())
    acct, = [x for x in read(ACCOUNT) if x["strategy"]=="drift" and x["start"]=="2025-03"
             and x["months"]=="16" and x["cost"]==cost]
    ratio={}
    first=["NVDA","AVGO","META","NFLX","WMT"]
    second=["MU","NEM","GE","CVS","INTC"]
    for s,x in lots.items():
        assert (x["entered"],x["exited"]) == (("2025-03-03","2026-01-02") if s in first else ("2026-01-07","2026-06-30"))
        gross=(D(x["spent"])-1)/(1+r)
        sale=(D(x["received"])+1)/(1-r)
        ratio[s]=sale/gross
        assert abs(D(x["fees"])-((gross+sale)*r+2)) < eps
    nv=ratio["NVDA"]
    both=ratio["MU"]+ratio["NEM"]
    u0=sum(ratio[s] for s in first[1:])/4
    v0=sum(ratio[s] for s in second[2:])/3
    def ticket(balance):
        assert balance/5>=25
        return (balance-5)/(5*(1+r))
    def net_sale(purchase,ratios):
        return purchase*(1-r)*ratios-5
    def january(u):
        return net_sale(ticket(cash),nv+4*u)
    def ending(u,v):
        return net_sale(ticket(january(u)),both+3*v)
    def needed_v(u):
        result=((goal+5)/((1-r)*ticket(january(u)))-both)/3
        assert abs(ending(u,result)-goal)<eps
        return result
    def needed_u(v):
        required_jan=5+5*(1+r)*(goal+5)/((1-r)*(both+3*v))
        result=((required_jan+5)/((1-r)*ticket(cash))-nv)/4
        assert abs(ending(result,v)-goal)<eps
        return result
    lo,hi=D("1"),D("4")
    assert ending(lo,lo)<goal<ending(hi,hi)
    for _ in range(135):
        mid=(lo+hi)/2
        if ending(mid,mid)<goal:lo=mid
        else:hi=mid
    assert abs(ending(hi,hi)-goal)<eps
    k=january(u0)
    q=ticket(k)
    original=ending(u0,v0)
    assert abs(k-sum(D(lots[s]["received"]) for s in first))<eps
    assert abs(original-sum(D(lots[s]["received"]) for s in second))<eps
    assert abs(original-D(acct["original_cash"]))<eps
    assert abs(original-D(acct["cash"]))<eps
    # General identity when two new holdings are funded equally. All other positions,
    # even repeated issuers, enter via their combined lifetime profit after every charge.
    nvnet=D(lots["NVDA"]["net"])
    intercept=goal-cash-nvnet+4
    slope=(1-r)*both-2*(1+r)
    assert slope>0
    other_net=sum(D(lots[s]["net"]) for s in first[1:]+second[2:])
    assert abs(original-(cash+nvnet+q*slope-4+other_net))<eps
    remaining=goal-sum(D(lots[s]["received"]) for s in second[:2])
    assert abs(remaining-(q*(1-r)*needed_v(u0)*3-3))<eps
    for x in (D("1"),D("1.25"),D("1.50"),D("1.75"),D("2")):
        frontier.append(dict(cost=cost,first_four_mean_gain_pct=to_percent(x),
                             required_second_three_mean_gain_pct=to_percent(needed_v(x)),
                             first_stage_after_cost_dollars=january(x)))
    outputs.append(dict(cost=cost,original=original,cushion=original-goal,original_january=k,
                        january_gross_ticket=q,original_first_four_mean_gain_pct=to_percent(u0),
                        original_second_three_mean_gain_pct=to_percent(v0),
                        required_first_four_pct_fixed_second=to_percent(needed_u(v0)),
                        required_second_three_pct_fixed_first=to_percent(needed_v(u0)),
                        required_second_three_received_fixed_first=remaining,
                        required_common_pct=to_percent(hi),first_only_loss_room_pp=100*(u0-needed_u(v0)),
                        second_only_loss_room_pp=100*(v0-needed_v(u0)),
                        general_intercept=intercept,general_slope_to_subtract=slope,
                        other_net_at_original_ticket=other_net,needed_other_net_at_original_ticket=intercept-slope*q))
def save(name,body):
    p=OUT/name
    if not p.exists():
        with p.open("xb") as handle:handle.write(body)
    assert p.read_bytes()==body
    return digest(p)
def write(name,data):
    buf=io.StringIO()
    w=csv.DictWriter(buf,fieldnames=list(data[0]),lineterminator="\n")
    w.writeheader()
    for row in data:
        w.writerow({k:f"{v:.10f}" if isinstance(v,D) else v for k,v in row.items()})
    return save(name,buf.getvalue().encode("ascii"))
receipt=dict(python=sys.version.split()[0],lots=digest(LOT),accounts=digest(ACCOUNT),
             script=digest(Path(__file__).resolve()),plan=digest(OUT/"Plan.md"),
             thresholds=write("Thresholds.csv",outputs),frontier=write("Tradeoff.csv",frontier))
save("Receipt.json",(json.dumps(receipt,sort_keys=True,indent=2)+"\n").encode("ascii"))
print((OUT/"Thresholds.csv").read_text())
print((OUT/"Tradeoff.csv").read_text())
