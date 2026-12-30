"""Evidence snapshot through board 0200. Static reports only. Python 3.12."""
from collections import Counter
from decimal import Decimal as D,ROUND_HALF_UP
from hashlib import sha256
from pathlib import Path
import csv
import json
import runpy

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
DIRECTORY="pulse33/evidence50/roadmap/"
NOW="2026-12-30 18:12 UTC"
BOARD="ops/transactions/applied-0200.json"
OLD="progress50/steps/Next.json"
STEPS="progress50/evidence/Steps.json"
RULES="progress50/evidence/round59/Result.json"
HALF="progress50/evidence/round56/Result.json"
LATER="live33/field/evidence50/Result.json"
NEUTRAL="live33/fixed/evidence50/closed/Reviewed.json"
NATIVE="live33/fixed/evidence50/field4/Reviewed.json"
DUR="progress50/ideas/round61/Durations.csv"
OVERLAP="progress50/evidence/round61/Result.json"
USD="pulse33/operator/paper/"
TEN="pulse33/evidence50/ten/TenProof.json"
CLOSED="pulse33/evidence50/ten/Closed.json"
HIST=USD+"history/Result.json"
CONT=USD+"continuity/Result.json"
CAP=USD+"Eligibility.json"
CHALLENGE="pulse33/challenge/fractional/Result.json"
USAGE="pulse33/ideas/critic/Check.json"
FORWARD=USD+"forward/Frozen.json"
EVIDENCE=[BOARD,OLD,STEPS,RULES,HALF,LATER,NEUTRAL,NATIVE,DUR,OVERLAP,TEN,CLOSED,HIST,CONT,CAP,
    CHALLENGE,"pulse33/challenge/fractional/Review.md",USAGE,FORWARD,USD+"Connection.md",USD+"Verified.json",USD+"contrast/Result.json",
    USD+"forward/Plan.md",USD+"forward/Review.md","pulse33/validation/portfolio/Review.md",
    "progress50/evidence/round59/Review.md","progress50/steps/amounts/README.md","progress50/ops/Seventeenth.md",
    "live33/fixed/operator/sixty/Report.md","live33/fixed/evidence50/field4/Review.md",
    "ops/transactions/applied-0195.json","ops/transactions/applied-0198.json","ops/transactions/applied-0199.json",
    DIRECTORY+"Roadmap.txt",DIRECTORY+"critic/proof.py",DIRECTORY+"controls/proof.py",DIRECTORY+"controls/Legacy.txt"]


def need(condition,why):
    if not condition: raise ValueError(why)


def canonical(d):
    return json.dumps(d,ensure_ascii=True,allow_nan=False,sort_keys=True,separators=(",",":")).encode("ascii")


def text(p):
    return (LAB/p).read_text(encoding="utf-8-sig")


def data(p):
    return json.loads(text(p))


def sources():
    return {p:sha256((LAB/p).read_bytes()).hexdigest() for p in EVIDENCE}


def pct(a,b):
    return None if not b else float((D(a)*100/D(b)).quantize(D(".0001"),rounding=ROUND_HALF_UP))


def item(title,a,b,verdict,date,evidence,**fields):
    need((a is None and b is None) or (type(a) is type(b) is int and 0<=a<=b and b>0),"invalid denominator")
    return dict(title=title,numerator=a,denominator=b,percent=pct(a,b),verdict=verdict,as_of=date,
                evidence=evidence,**fields)


def panel():
    return json.JSONDecoder().raw_decode(text(DIRECTORY+"Roadmap.txt").split("const model=",1)[1])[0]


def board():
    out={}
    for n in (195,198,199,200):
        p=f"ops/transactions/applied-{n:04d}.json"
        t=data(p)
        opened=set(t["open"])
        closed=set(t["closed"])
        need(not opened&closed and len(closed)==len(t["closed"]) and len(opened)==len(t["open"]),"task duplication")
        area={x for x in closed|opened if 572<=int(x.split("-")[1])<=601}
        out[n]=dict(as_of=t["stamp"],closed=len(closed),open=len(opened),pulse_total=len(area),
                    pulse_done=len(area&closed),pulse_pending=sorted(area&opened),evidence=p)
    need(t["stamp"]==NOW and len(closed)==596 and opened=={"PIP-13","PIP-332","PIP-571","PIP-594","PIP-601"},
         "snapshot drift")
    need(area=={f"PIP-{i}" for i in range(572,602)} and len(area&closed)==28,"study IDs")
    for name,pin in t["proof"].items():
        need(name.startswith("work/pip-lab-v1/pulse33/") and sha256((LAB.parents[1]/name).read_bytes()).hexdigest()==pin,
             "board proof changed")
    return dict(transaction="0200",as_of=NOW,closed=len(closed),total=len(closed|opened),
                open=sorted(opened),work_snapshots=list(out.values()),task_hashes=t["after"],
                note="Changing task lists count research work only. PIP-601 results are outside this snapshot.")


def original():
    initial=data(STEPS)
    goals=initial["goals"]["checks"]
    need([r["state"] for r in goals]==["pass","fail","fail","unknown"],"prior goal states")
    gain=D(goals[0]["end_usd"])-8
    bars=[]
    for ref,scenario in zip(initial["bars"],goals[1:3],strict=True):
        deficit=8-D(scenario["end_usd"])
        setback=gain+deficit
        coverage=(100*gain/setback).quantize(D(".1"),rounding=ROUND_HALF_UP)
        need(D(str(ref["percent"]))==coverage and D(ref["gap_usd"])==deficit,"legacy sensitivity")
        bars.append(dict(id=ref["id"],gain_usd=str(gain),setback_usd=str(setback),shortfall_usd=str(deficit),
                         percent=float(coverage),end_usd=scenario["end_usd"]))
    return dict(as_of=initial["scope"],checks=goals,sample=initial["sample"],
                score=[sum(r["state"]=="pass" for r in goals),len(goals)],
                statuses=[r["state"] for r in goals],historical_sales=initial["sample"]["sales"],
                coverage=bars,evidence=[STEPS],note="Archived profit cushion divided by each setback. Separate from checklist completion and new sales.")


def formal(model,critic):
    base=data(OLD)["steps"]
    official=data(RULES)["official"]
    f=data(HALF)
    scans=data(LATER)
    ref=data(NEUTRAL)
    native=data(NATIVE)
    path=data(OVERLAP)
    need([k["title"] for k in base]==[k["title"] for k in model["steps"]],"renamed gates")
    for n in ("all","exact50"):
        need(all(f[n][k]==v for k,v in model["checksNow"][n].items()),"scan count mismatch")
    need(f["qualified"]==[] and f["first"] is None and f["verified_trades"]==0 and
         sum(x["matched"] for x in scans["projected_rows"])==31 and scans["affirmative_votes"]["MACRO_CHIEF"]==0
         and scans["completed_pairs"]==0,"independent candidate appears")
    need(ref["assigned"]==5 and sum(g["counts"]["success"] for r in ref["rounds"] for g in r["groups"])==0,
         "neutral reference changed")
    need(native["availability"]==[0,3] and native["first_sizes"]=={"400000":8,"600000":3}
         and native["requests"]["sale"]==1 and native["cuts"]["verified"]==12
         and native["credit"]==ref["credit_added"]==scans["credit_added"]==0,"new claim")
    need(native["market"]==ref["market"]==scans["milestone"]==official["market"]==[1,4] and
         native["fresh_sales"]==ref["fresh_sales"]==scans["fresh_sales"]==official["paper"]==[0,100],"new evidence")
    need(sum(r["repeated_paths"] for r in path["threshold"]["cases"])==60 and path["official"]["verified_trades"]==0,
         "duplicate restarts")
    rows=list(csv.DictReader(text(DUR).splitlines()))
    need(len(rows)==len({(r["window"],r["hours"],r["feed"],r["micro"]) for r in rows})==24,"hold sample")
    full=[r for r in rows if r["window"]=="full"]
    restart=[r for r in rows if r["window"]=="restart"]
    need(len(full)==len(restart)==12 and sum(int(r["passed"]) for r in full)==0,"history changed")
    held={k:sum(D(r[k])>8 for r in full) for k in ("cash","no_best","no_asset")}
    held.update(sales_minimum=sum(int(r["sales"])>=100 for r in full),
                all_checks=sum(int(r["passed"]) for r in full),
                restart_above_cash=sum(D(r["cash"])>8 for r in restart),per_window=len(full))
    need(all(set(r["feed"] for r in full if r["hours"]==str(h) and int(r["sales"])>=100 and
                 D(r["no_asset"])>8)!={"kucoin","binance"} for h in (24,48,72)),"rule needs reassessment")
    market=sum(r[0]=="done" for r in model["steps"][0]["todo"])
    score=[[market,4],[0,1],[0,1],native["fresh_sales"],[0,4],None]
    for steps in [base,model["steps"]]:
        need(score==[[s["gone"],s["n"]] if s.get("n") else None for s in steps]==critic["score"],"prior scores")
    reasons=[
      ("blocked","Only the market requirements are verified. Of 88 half-USDC reviews, zero had a usable price pair. The later 60-cent trial had one reverse request but no accepted pair or certified joint risk approval.",
       "Independently confirm the first eligible PumpSwap record with its original votes and preceding refusals.",[RULES,HALF,LATER,NEUTRAL,NATIVE],False),
      ("blocked","All 12 long holding-period cases grew after modeled costs. No holding period cleared the trade-count and removal checks on both feeds. No rule passed every prerequisite.",
       "After the market checks, verify one fixed rule at the intended size, costs and exits on comparable feeds and a later restart.",[DUR,"progress50/ops/Seventeenth.md",RULES],False),
      ("blocked","The approved rule and original trade evidence are missing. An indicative pair is not a settled exit. The US stock case stayed in cash at the $8 limit.",
       "Record a new signal, actual modeled size, both prices, expenses, open debits and the complete sale. A traced loss can count.",[NATIVE,CAP,CLOSED],False),
      ("waiting","No qualifying first round trip exists. All 60 three-day restart sales repeated earlier paths. The eight stock rows use a separate symbol and one price interval.",
       "Reuse the first eligible record once in the same account. Review at 10, 25, 50 and 100. A rule change restarts the series.",[OVERLAP,NATIVE,TEN],False),
      ("untested","None of the four checks has been run on a qualifying set of 100 new sales. Zero measures tests passed so far.",
       "Compare with cash and holding, add $0.0002 per side, remove the best sale and remove the strongest coin independently.",[OLD,OVERLAP,NATIVE],False),
      ("owner_decision","A pilot needs a separate decision. No simulated outcome authorizes money movement.",
       "Keep trading blocked. The owner decides only after an evidence review and protective limits.",[BOARD,OLD],False)]
    gates=[]
    for i,(step,point,desc) in enumerate(zip(model["steps"],score,reasons,strict=True),1):
        state,why,next_action,files,changed=desc
        a,b=point or (None,None)
        gates.append(item(step["title"],a,b,state,NOW,files,step=i,unit=step["measure"] or None,why=why,
               next=next_action,changed=changed,owner=step["who"]))
    gates[0].update(criteria=[row[2] for row in model["steps"][0]["todo"]],
                    accepted=[True,False,False,False],scan_counts=model["checksNow"])
    gates[0]["next"]="Verify one first-in-order PumpSwap candidate independently. Match asset, pool and migration source at scan and review within 90 seconds, confirm Migration, Rug Guard and Macro Chief on that candidate and keep the preceding refusals."
    for gate,source in zip(gates,model["steps"],strict=True):
        gate["requirements"]=[dict(title=t[1],state=t[0],description=t[2]) for t in source["todo"]]
    gates[1]["historical"]=held
    gates[3]["checkpoints"]=[10,25,50,100]
    gates[4]["evaluated"]=0
    return gates,score


def paper_metrics(snapshot):
    metrics={}
    def put(key,title,a,b,state,date,sources,**fields):
        metrics[key]=item(title,a,b,state,date,sources,credit_added=0,**fields)
    put("work","Tasks PIP-572 through PIP-601 closed",snapshot["work_snapshots"][-1]["pulse_done"],
        snapshot["work_snapshots"][-1]["pulse_total"],"research_work_only",NOW,[BOARD],
        next="Only close a study after the relevant fixed endpoints have been checked.",
        pending=snapshot["work_snapshots"][-1]["pulse_pending"])
    ta="pulse33/validation/portfolio/Review.md"
    need("All ten December 31 marks and all 1,075 reference outcomes are pending" in text(ta),"Taiwan marks")
    put("taiwan","Frozen Taiwan names with a next-session mark",0,10,"pending",NOW,[ta,BOARD],
        next="Compare the ten selected names with all 1,075 references after the December 31 close.")
    plan=text(USD+"forward/Plan.md")
    times=["18:30","18:47","19:02","19:19","20:32","20:49"]
    stamp=data(FORWARD)["fixed"]
    need(stamp.startswith("2026-12-30T18:12:05") and all(t+"–" in plan for t in times)
         and "It contains no observed performance" in text(USD+"forward/Review.md"),"setup cutoff")
    put("forward","US observation windows recorded at design freeze",0,len(times),"scheduled_only",stamp,
        [FORWARD,USD+"forward/Plan.md",USD+"forward/Review.md",BOARD],starts_utc=times,
        next="Keep six window dispositions and three potential paired comparisons separate. Missing is unresolved. This snapshot excludes later observations.")
    native=data(NATIVE)
    need(native["requests"]==dict(entry=3,sale=1,price=3) and
        native["reasons"]==dict(entry_impact=1,entry_wrong_pool=1,exit_response=1),"native observations")
    put("native_screens","Native-size public diagnostic rounds checked",native["cuts"]["verified"],12,
        "completed", "2026-12-30",[NATIVE],distinct_first_sizes=native["first_sizes"])
    put("native_pairs","60-cent assignments yielding an acceptable pair",*native["availability"],
        "no_usable_pair","2026-12-30",[NATIVE,"live33/fixed/operator/sixty/Report.md"],
        reasons=native["reasons"],requests=native["requests"],scope="Three assignments. One reverse request. Wrong size for the half-USDC gate.")
    a=data(TEN)
    b=data(CLOSED)
    jobs=set(a["unchanged_earlier_jobs"])|{"usquote"}
    need(len(jobs)==a["independent"]["peak"]==10 and a["independent"]["common_ns"]>0 and
         b["matching_job_digests"]==3*len(jobs) and b["actual_orders"]==a["orders"]==0,"simulation proofs")
    put("simulations","Offline jobs with matching receipts",b["matching_job_digests"]//3,len(jobs),
        "reproduced","2026-12-30",[TEN,CLOSED],jobs=sorted(jobs),common_ns=a["independent"]["common_ns"],
        scope="Each job is a research calculation. Jobs are not independent trades.")
    path=USD+"Connection.md"
    need("Both paper data paths responded" in text(path) and "reconnected app" in text(path)
        and "Alpaca Trading API" in text(path),"previous responses")
    put("connections","Documented paper data connections that returned data",2,2,
        "past_responses","2026-12-30",[path],scope="No current service status or order permissions inferred.")
    verified=data(USD+"Verified.json")["replayed"]
    for p in [HIST,CAP,USD+"contrast/Result.json"]:
        need(verified[p[len(USD):]]==sha256((LAB/p).read_bytes()).hexdigest(),"earlier hash "+p)
    cap=data(CAP)
    limit=D(cap["total_cost_ceiling_usd"])
    low=D(cap["fractional_minimum_usd"])
    need(D(cap["capital_usd"])==8 and limit==D(".80") and low==1 and cap["below_venue_minimum_before_costs"]
        and cap["orders"]==0 and cap["eligible_for_paper_order"] is cap["execution_allowed"] is False,"stock policy")
    aa=b["accounting"]
    proof=a["usquote"]["screen"]
    need(set(proof["symbols_selected"].values())=={"AAPL"} and len(proof["symbols_selected"])==2 and
         aa["unique_symbol_windows"]==1 and aa["alternative_rows"]==12 and aa["blocked_rows"]==4 and
         aa["modeled_rows_with_losses"]==8 and proof["real_sales"]==0,"double-counted alternative")
    put("stock_size","Capped US stock choices meeting the minimum",0,1,"blocked",proof["exit_time"],[CAP,CLOSED],
        numerator_unit="eligible policies",total_limit_usd=str(limit),minimum_usd=str(low),
        gap_usd_before_fees=str(low-limit),note="The $1 illustration and $40,000 account are separate assumptions.")
    put("stock_interval","Apple intervals priced for both selectors",1,1,"modeled_loss",proof["exit_time"],
        [TEN,CLOSED],start=proof["entry_time"],selectors=proof["symbols_selected"],accounting=aa)
    track=data(CONT)
    times=track["observations_utc"]
    need(len(set(times))==5 and sorted(times)==times and times[0]==proof["entry_time"] and times[2]==proof["exit_time"],
        "source chronology")
    put("repeated","US screening records independently compared",len(times),5,"observed",times[-1],[CONT],
        chronology=times,scope="Five observed snapshots of the same named stocks.")
    for field,label in (("tickers","ticker"),("issuer_proxy","issuer")):
        group=track[field]
        obs=list(map(set,group["observations"]))
        always=set.intersection(*obs)
        ever=set.union(*obs)
        survived=sum(len(a&b) for a,b in zip(obs,obs[1:]))
        passes=sum(map(len,obs))
        trials=group["sample"]
        d=sum(map(len,obs[:-1]))
        need(len(obs)==group["n"]==5 and group["passed_records"]==passes and set(group["ever_passed"])==ever
            and set(group["always_observed"])==always and group["passes_with_follow_up"]==d,"continuity")
        put(label+"_passes","Accepted "+label+" checks",passes,trials*len(obs),"observed",times[-1],[CONT],
            repeated_exposure=True,ever=len(ever))
        put(label+"_continuous","Passed all five checks by "+label,len(always),trials,"observed",times[-1],[CONT],
            names=sorted(always))
        put(label+"_next","Passed again at next screen by "+label,survived,d,"observed",times[-1],[CONT])
    need([[*sorted(set("Alphabet" if x in ("GOOG","GOOGL") else x for x in row))]
          for row in track["tickers"]["observations"]]==[sorted(x) for x in track["issuer_proxy"]["observations"]],
          "multiple classes counted as issuers")
    contrast=data(USD+"contrast/Result.json")
    for label in ["movers","regular"]:
        g=contrast["groups"][label]
        need(sum(g["statuses"].values())==g["total"] and g["statuses"].get("pass",0)==g["passed"],"contrast")
        put(label,"One-time screen of "+label,g["passed"],g["total"],"observed",contrast["asof"],
            [USD+"contrast/Result.json"],fresh=g["fresh"])
    rows=data(HIST)
    pairs=rows["pairs"]
    dates=[r["day"] for r in pairs]
    need(dates==sorted(set(dates)) and len(dates)==20 and all(r["state"]=="pair"
         and r["entry"]["reason"]==r["exit"]["reason"]=="pass"
         and r["entry"]["time"]<r["exit"]["time"] for r in pairs),"historical pairs")
    put("history","Apple full-session offer and bid intervals priced",len(dates),20,"replayed",dates[-1],
        [HIST],first=dates[0],scope="Twenty full sessions, two short sessions excluded by design.")
    need([c["rate"] for c in rows["comparisons"]]==[0,5,20],"fee ladder")
    for comp in rows["comparisons"]:
        rate=comp["rate"]
        k=D(rate)/10000
        nets=[D(p["exit"]["bid"])/D(p["entry"]["ask"])*(1-k)-(1+k) for p in pairs]
        pos=sum(n>0 for n in nets)
        need(comp["positive"]==pos and abs(D(comp["full_net"])-sum(nets))<D("1e-9")
             and abs(D(comp["excluding_best"])-sum(nets)+max(nets))<D("1e-9"),"after-cost history")
        put("apple_"+str(rate),f"Positive historical intervals at {rate} basis points per side",pos,
            len(nets),"replay_only",dates[-1],[HIST],start=dates[0],net_usd=comp["full_net"],
            net_without_best_usd=comp["excluding_best"],scope="Same 20 intervals, $1 each. Above the capped amount.")
    return metrics


def outcomes(controls):
    legacy=controls["legacy"]
    legacy["evidence"]=[DIRECTORY+"controls/Legacy.txt",DIRECTORY+"controls/proof.py"]
    legacy["doubling"]=item("Historical cases showing settled equity at $16",legacy["observed_doublings"],
        legacy["histories"],"no_verified_hit_five_unresolved","2026-12-28",legacy["evidence"],
        priced_endings=legacy["known"],unresolved=len(legacy["unknown"]),independent_trials=False)
    usd=controls["usd"]
    usage=data(USAGE)["cases"]
    frac=[r for r in usage if r["cost"]=="fractional" and r["capital"]==8]
    strategy,=[r for r in frac if r["rule"]=="strategy"]
    crossing=next(r for r in strategy["monthly"] if D(r["closing"])>=16)
    cashout=sum(D(r["cash"])>=16 for r in frac)
    need((crossing["month"],crossing["sales"])==("2021-03",0) and len(frac)==4 and cashout==3 and
         all(abs(D(x["cash"])-D(usd["fractional"][x["rule"]]["end"]))<=D(".000001") for x in frac),
         "fractional scenario")
    account=data("pulse33/ideas/Result.json")["accounts"]
    usd["stock_closures"]={}
    for r in usage:
        if r["period"]!="full" or r["rule"]!="strategy": continue
        category=str(r["capital"])+"_"+r["cost"]
        row=account[str(r["capital"])][r["cost"]]["strategy"]
        need((row["buys"],row["sales"],row["full_closures"])==(r["buys"],r["sales"],r["closures"]),
             "complete position exits")
        usd["stock_closures"][category]=item("Fully closed positions under "+category,r["closures"],100,
           "below_historical_minimum","2026-06-30",[USAGE,"pulse33/ideas/Result.json"],
           buys=r["buys"],sell_orders=r["sales"],start="2016-01",fresh_sale_credit=0)
    need(len(usd["stock_closures"])==5,"missing stock illustration")
    usd["stock_terms"]={"standard":"$25 minimum, $1 plus 5 basis points each way.",
        "stress":"$25 minimum, $1 plus 20 basis points each way.",
        "fractional":"Assumed $0.25 minimum, no flat fee, 5 basis points each way. Four allocations near $2 each at inception exceed the $0.80 cap."}
    usd["fractional_test"]=item("Sector comparison with hypothetical endings at least $16",
        cashout,len(frac),"different_terms","2026-06-30",[USAGE,"pulse33/ideas/Result.json"],
        starts="2016-01",first_monthly_mark=crossing["month"],sales_in_that_month=crossing["sales"],
        scope="Three investments and idle cash, with artificial low-cost fractional sizing. This mark is not a settled doubling date.")
    challenge=data(CHALLENGE)
    trials=challenge["cases"]
    winners=[r for r in trials if D(r["terminal_usd"])>=16]
    limited=[r for r in trials if r["policy"]=="Cap"]
    need(len(trials)==36 and len(winners)==3 and all(x["policy"]=="SPY" and x["start"]=="2020-01"
        for x in winners) and len(limited)==6 and all(r["status"]=="no_purchase" and D(r["terminal_usd"])==8
        for r in limited),"fractional cap")
    usd["etf_test"]=item("ETF scenarios with ending cash at least $16",len(winners),len(trials),
        "different_terms","2026-06-30",[CHALLENGE,"pulse33/challenge/fractional/Review.md"],
        hypothetical_sales=sum(r["status"]=="hypothetical_sales" for r in trials),capped_idle=len(limited),
        winning_endpoints={w["cost"]:w["terminal_usd"] for w in winners},
        scope="One larger SPY assumption starting January 2020 at three fee levels. Six capped scenarios stayed idle.")
    t=usd["targets"]
    usd["target_average"]=item("$40,000 scenarios averaging $4,000 per month across the full period",
        t["overall"],t["completed"],"no_completed_pass","2026-12-30",
        ["pulse33/ideas/Result.json","pulse33/robustness/Result.json",DIRECTORY+"controls/proof.py"],
        withheld=t["withheld"],cash_controls=t["cash"],
        scope="Stock USD and crypto parity cases reported separately. Repeated scenarios, differing periods and cash controls. Not a probability.")
    for key in ("standard","stress"):
        record=usd["stock"][key]
        usd["stock_"+key]=item("US sector strategy months gaining at least $4,000, "+key,
            record["months_at_4000"],record["months"],"below_sustained_goal","2026-06-30",
            ["pulse33/ideas/Result.json"],start="2016-01",mean_usd=record["overall_mean"])
    return legacy,usd


def calculate():
    heads=board()
    controls=runpy.run_path(str(HERE/"controls/proof.py"))["proof"]()
    critic=runpy.run_path(str(HERE/"critic/proof.py"))["proof"]()
    gates,score=formal(panel(),critic)
    legacy,usd=outcomes(controls)
    research=paper_metrics(heads)
    need(critic["live_authority"] is False and critic["credit_added"]==0 and critic["verified_trades"]==0,
         "credit disputed")
    return dict(board=heads,gates=gates,formal_score=score,original=original(),research=research,legacy=legacy,
        usd=usd,controls=dict(legacy_checks=controls["checks"],critic_checks=critic["checks"],
        candidate=critic["native"],live_authority=False,live_eight="blocked",verified_trades=0,credit_added=0,
        roadmap_sha256=sha256((HERE/"Roadmap.txt").read_bytes()).hexdigest(),
        progress_sha256=sha256((HERE/"controls/Legacy.txt").read_bytes()).hexdigest(),
        basis="Through board 0200 only. Ratios describe completion or observed samples. No odds or live authority."))


def verify():
    pins=sources()
    need((HERE/"Inputs.json").read_bytes()==canonical(pins),"prior source or independent checker changed")
    payload=calculate()
    raw=canonical(payload)
    need(raw==(HERE/"Result.json").read_bytes(),"snapshot differs")
    for entry in (payload["gates"]+list(payload["research"].values())):
        need(all((LAB/p).is_file() for p in entry["evidence"]),"missing receipt")
    need({row["id"] for row in data(DIRECTORY+"Owners.json")}=={"evidence50","controls","critic"},"authors")
    return dict(transaction=payload["board"]["transaction"],inputs=len(pins),
                result_sha256=sha256(raw).hexdigest(),formal_score=payload["formal_score"],live_authority=False)


if __name__=="__main__":
    print(json.dumps(verify(),ensure_ascii=True))
