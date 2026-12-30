"""Separate synthetic clock, funding and fill checks on copies of the sealed ETF experiment."""
from copy import deepcopy
from decimal import Decimal as D, localcontext
from pathlib import Path
from hashlib import sha256
import runpy,json

HERE=Path(__file__).resolve().parent


def need(ok,msg):
    if not ok:
        raise ValueError(msg)


def verify():
    simfile=HERE/"simulate.py"
    need(sha256(simfile.read_bytes()).hexdigest()=="14f2489cc4b110f4ac3b7c30a5806df08d84c15307b23f5b707340e94b571101","source")
    sim=runpy.run_path(str(simfile))
    data=sim["calendar"]()
    rejected=[]
    samples=[]
    def refuse(label,func,text,exception=sim["Unpriced"]):
        try:
            func()
        except exception as err:
            need(str(err)==text,"denial")
            rejected.append(label)
            return
        raise AssertionError(label)
    with localcontext() as ctx:
        ctx.prec=60
        for start in ("2020-01","2024-01"):
            history=sim["panel"](data,start)
            prices,first,ends=history
            for cost in sim["COSTS"]:
                def run(history=history,**kwargs):
                    return sim["account"](history,start,cost,"Pair",**kwargs)
                primary,fixed=run()
                perturbed=deepcopy(history)
                perturbed[0][ends[-1]]["SPY"]*=D("1.5")
                alt,tail=run(perturbed)
                need(tail[:-1]==fixed[:-1] and tail[-1]["liquidation"]>fixed[-1]["liquidation"] and
                     primary["entry_fees_usd"]==alt["entry_fees_usd"],"future contamination")
                rounded=run(by_ticket=True)[0]
                need(D(primary["terminal_usd"])-D(rounded["terminal_usd"])==D(".03"),"rounding rule")
                skipped={}
                for mask in [("SPY",),("IWM",),("IWM","SPY")]:
                    incomplete,_=run(omit=mask)
                    n=2-len(mask)
                    fixed_charge=D(".35") if cost=="Ticket" else 0
                    need(incomplete["simulated_buys"]==incomplete["simulated_sales"]==n and
                         incomplete["skipped_fills"]==len(mask) and D(incomplete["notional_usd"])==n*3 and
                         D(incomplete["fees_usd"])==(D(".03")+2*fixed_charge if n else 0),"missed fill")
                    if not n:
                        need(incomplete["terminal_usd"]=="8.00","no fill")
                    skipped["+".join(mask)]=incomplete["terminal_usd"]
                for name in sim["ASSETS"]:
                    refuse("/".join([start,cost,"unsold",name]),lambda:run(unfilled=(name,)),"unconfirmed sale")
                samples.append(dict(start=start,cost=cost,main_usd=primary["terminal_usd"],
                    incorrectly_rounded_usd=rounded["terminal_usd"],without_entry_usd=skipped,
                    unsold_position_cash_end_usd=None))
            for label,d in (("entry",first),("month12",ends[11]),("terminal",ends[-1])):
                clone=deepcopy(history)
                del clone[0][d]["SPY"]
                refuse(start+"/"+label,lambda:run(clone),"missing SPY on "+str(d))
            for invalid in ("0","-1","NaN","Infinity"):
                clone=deepcopy(history)
                clone[0][ends[-1]]["IWM"]=D(invalid)
                refuse(start+"/"+invalid,lambda:run(clone),"missing IWM on "+str(ends[-1]))
            too_small=deepcopy(history)
            too_small[0][ends[-1]]["SPY"]=D("1.00")
            refuse(start+"/tiny_exit",lambda:run(too_small),"unconfirmed sale")
            expensive,_=run(override=(D(".002"),D(1)))
            need(expensive["insufficient"]==2 and expensive["terminal_usd"]=="8.00" and not expensive["simulated_sales"],"fees")
        def reserve(n,flat=0):
            return sim["entry"](prices,first,{"SPY":D(n)},D(1),D(".0005"),D(flat))
        need(reserve("0.99")[2]["below_minimum"]==1 and reserve("1.00")[1]==D("6.99"),"buy floor")
        need(reserve("7.99")[1]==0 and reserve("8.00")[2]["insufficient"]==1,"reserve")
        need(reserve("7.64",".35")[1]==0 and reserve("7.65",".35")[2]["insufficient"]==1,"ticket reserve")
        refuse("fractional cents",lambda:reserve("1.009"),"offer",ValueError)
        need(sim["floor"](D("0.123456789999"),sim["TICK"])==D("0.123456789"),"units")
        need(sim["sale"]({first:{"SPY":D(100)}},first,{"SPY":D(".01")},D(7),D(0),D(0),True)["liquidation"]==D("7.98"),"exit floor")
    need(len(samples)==6 and len(rejected)==29,"coverage")
    return dict(research_only=True,orders=0,sensitivity_only=True,paired_cases=samples,refusals=rejected,
        absent_opening_outcomes=18,missing_sales_withheld=12,changed_future_checks=6,
        one_dollar_ticket_entry_budget_usd="8.01",one_dollar_ticket_unaffordable=True,
        last_supported_notional_usd={"base":"7.99","ticket":"7.64"},
        caution="Notional funding only. No evidence of eligibility or realized sale.")


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True,allow_nan=False))
