"""Summarize all fixed annual starts, monthly continuing paths and separate cash tests."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import csv,io,json,statistics,collections
from archive import read,HOME,require,sha,START,GOAL,MONEY,save,table,date,DAY,interpreter,SOURCE
from portfolio import BP,FRESH,PRIMARY,CASES,streak
from draw import FIRST
CYCLE="fe4789c1c7a23f0d9fd02fab3aa0d072afaf1e2b4aa8f2426380051ba0bb0ec4"
PAYOUT="d272d25dbd3bc53712244c44971b21730b3cb66673214688a8f9a34a19d42886"
IND_ROLL="af6a3363d32f072291567100eb826333522a1264e69d5247758d64912148dc49"
INDEPENDENT={"Match.json":"219b867d3d2a8f08bf944a2e6968b943c4c80147288a23a2d3496f9549729792",
             "Challenge.json":"765947955a973540c842a86f9cbd9fa0cb5be7af151405426f1c284c536d10e8","Rolling.csv":IND_ROLL}
EX=CASES+("draw",)
DURATION=12
TARGET=DURATION*GOAL
def usd(i):
    sign="-" if i<0 else ""
    return sign+str(abs(i)//MONEY)+"."+str(abs(i)%MONEY).zfill(6)
def frombytes(b):
    return list(csv.DictReader(b.decode('ascii').splitlines(),strict=True))
def rows(name,d):
    return frombytes(read(HOME/name,d[name]))
def fetch():
    d=json.loads(read(HOME/"Results.json",FIRST))["outputs"]
    d.update(json.loads(read(HOME/"DrawResults.json",PAYOUT))["files"])
    q=json.loads(read(HOME/"CountResults.json",CYCLE))
    d["Count.csv"]=q["summary"];d["Intervals.csv"]=q["intervals"]
    for f,p in INDEPENDENT.items():read(HOME/"independent"/f,p)
    active={};monthly=collections.defaultdict(list)
    for pref in ("","Draw"):
        for x in rows(pref+"Accounts.csv",d):
            key=(x["period"],int(x["bp"]),x.get("case","draw"))
            require(key not in active,"duplicate")
            active[key]=x
        for r in rows(pref+"Details.csv",d):
            key=(r["period"],int(r["bp"]),r.get("case","draw"))
            active[key].update(r)
        for r in rows(pref+"Months.csv",d):
            key=(r["period"],int(r["bp"]),r.get("case","draw"))
            monthly[key].append(r)
    require(len(active)==len(monthly)==900,"matrix")
    # Normalize display-only fields. Use integer microdollars in reconciliation.
    norm={}
    for key,x in active.items():
        mm=monthly[key];p,b,c=key
        require(sum(int(r["net"])for r in mm)==int(x["net"]) and
                sum(int(r["paid"])for r in mm)==int(x["paid"]),"annual sum")
        require(int(x["end_cash"])+int(x["paid"])==START+int(x["net"]),"closed gain")
        norm[key]=dict(net=int(x["net"]),cash=int(x["end_cash"]),paid=int(x["paid"]),
            best_asset=x.get("best_symbol",""),best_total=int(x.get("best_total",0)),max_sale=int(x.get("best_net",0)),
            high=int(x["peak"]),usd=int(x["worst"]),ppm=int(x.get("marked_ppm",x.get("draw_ppm"))),
            excess=int(x["excess"]),sales=int(x.get("sales",x.get("legs"))),cost=int(x["cost"]),
            gross=int(x["gross"]),months=len(mm),paid_full=sum(int(r["paid"])==GOAL for r in mm),
            paid_some=sum(int(r["paid"])>0 for r in mm),hits=sum(int(r["net"])>=GOAL for r in mm),
            positive=sum(int(r["net"])>0 for r in mm),negative=sum(int(r["net"])<0 for r in mm),
            streak=streak(int(r["paid"])==GOAL for r in mm),exclusion=x.get("chosen_exclusion",""))
        y=norm[key]
        if c=="draw":
            require(y["paid_full"]==int(x["met"])and y["streak"]==int(x["run"]),"draw payments")
        else:require(y["hits"]==int(x["hits"])and y["paid_full"]==int(x["full_paid"]),"active totals")
    return d,norm,monthly

def block(hist,index,n):
    piece=hist[index:index+n]
    require(len(piece)==n,"slice")
    first=hist[index-1]if index else None
    initial=int(first["settled"])if first else START
    mark=int(first["marked"])if first else START
    settled=int(piece[-1]["settled"]);final=int(piece[-1]["marked"])
    paid=sum(int(v["paid"])for v in piece);net=sum(int(v["net"])for v in piece)
    require(initial+net==settled+paid,"closed period")
    return dict(month0=piece[0]["month"],month11=piece[-1]["month"],starting_settled=initial,starting_marked=mark,
          sales=sum(int(r.get("sales",r.get("legs")))for r in piece),realized_net=net,paid=paid,
          ending_settled=settled,ending_marked=final,change_marked_incl_paid=final+paid-mark,
          hit_months=sum(int(r["net"])>=GOAL for r in piece),paid_months=sum(int(r["paid"])==GOAL for r in piece))
def checks(history):
    independent=frombytes(read(HOME/"independent/Rolling.csv",IND_ROLL))
    index={(int(row["bp"]),row["case"],row["month0"]):row for row in independent}
    require(len(independent)==len(index)==720,"rolling source")
    rows={}
    for b in BP:
        for c in EX:
            chain=history["full",b,c]
            require(len(chain)==83,"continuing length")
            for i,p in enumerate(FRESH):
                z=block(chain,i,12)
                require(z['month0']==p,"annual start")
                if c!="draw":
                    ref=index[b,c,p]
                    require(all(str(v)==ref[k]for k,v in z.items()),"independent rolls")
                rows[p,b,c]=z
    return rows
def out(csvname,raw,create):
    require(raw,"rows")
    fields=list(raw[0])
    require(all(list(r)==fields for r in raw),"schema mix")
    return save(csvname,table(fields,[[r[k]for k in fields]for r in raw]),create)
def mu(cents):
    return (str(cents//2) if not cents%2 else str(cents/2))
def comparison(lab,record):
    # An explicit overlap interval, retaining dates for every diagnostic success.
    hits=[r for r in record if r["value"]>=TARGET]
    if not hits:return dict(name=lab,count=0,starts=[],shared=[],disjoint=0)
    last=None;distinct=0
    for r in hits:
        a,z=FRESH[r["month"]]
        if not last or a>last:distinct+=1;last=z
    a=max(FRESH[r["month"]][0]for r in hits)
    z=min(FRESH[r["month"]][1]for r in hits)
    return dict(name=lab,count=len(hits),starts=[r["month"]for r in hits],shared=[str(a),str(z)]if a<=z else [],disjoint=distinct)
def collect(mat,clock):
    groups={}
    for b in BP:
        for c in EX:
            entries=[dict(month=p,value=mat[p,b,c]["net"])for p in FRESH]
            rolled=[dict(month=p,value=clock[p,b,c]["realized_net"])for p in FRESH]
            marked=[dict(month=p,value=clock[p,b,c]["change_marked_incl_paid"])for p in FRESH]
            distributions=[dict(month=p,value=clock[p,b,c]["paid"])for p in FRESH]
            def projected(attr):return [dict(month=p,value=mat[p,b,c][attr])for p in FRESH]
            def count(attr):return sum(mat[p,b,c][attr]>=100 for p in FRESH)
            def peak(values):return max(values,key=lambda v:v["value"])
            def smallest(values):return min(values,key=lambda v:v["value"])
            regular=sorted(r["value"]for r in entries)
            groups[f"{b}/{c}"]=dict(annual=comparison("fresh annual closes",entries),
                rolling=comparison("continuing settled changes",rolled),rolling_marked=comparison("continuing marked changes",marked),
                rolling_paid=comparison("continuing withdrawals",distributions),
                highest=peak(entries),lowest=smallest(entries),median_x2=regular[35]+regular[36],
                gain=sum(v>0 for v in regular),loss=sum(v<0 for v in regular),at_least_100=count("sales"),
                most_sales=peak(projected("sales")),highest_dd=peak(projected("ppm")),
                hits_clear=[p for p in FRESH if mat[p,b,c]["net"]>=TARGET and not mat[p,b,c]["excess"]],
                withdraw_winner=peak(projected("paid")),withdraw_full=peak(projected("paid_full")),
                median_paid_x2=sum(sorted(r["value"]for r in projected("paid"))[35:37]),
                most_full_in_row=peak(projected("streak")),rolling_net=peak(rolled),rolling_low=smallest(rolled),
                rolling_gain=peak(marked),rolling_drop=smallest(marked),rolling_payout=peak(distributions),
                greater_than_hold=sum(mat[p,b,c]["net"]>mat[p,b,"hold"]["net"]for p in FRESH),
                after_best=([p for p in FRESH if mat[p,b,c]["net"]-max(mat[p,b,c]["best_total"],0)>=TARGET]if c!="draw" else None),
                january=sum(z["value"]>=TARGET and z["month"].endswith("-01")for z in entries),
                after_2020=max((z for z in entries if z["month"]>="2021-01"),key=lambda k:k["value"]))
    return groups
def financial(mat,chron,clock):
    campaign=[];fresh=[];years=[];sides=[]
    for p in PRIMARY|FRESH:
        for b in BP:
            for c in EX:
                r=mat[p,b,c]
                a=dict(start=p,bp=b,case=c,months=r['months'],net=usd(r["net"]),gross=usd(r["gross"]),
                   charges=usd(r["cost"]),paid=usd(r["paid"]),end_cash=usd(r["cash"]),benefit=usd(r["net"]+START),
                   target=usd(r["months"]*GOAL),target_gap=usd(r["months"]*GOAL-r["net"]),
                   sales=r["sales"],months_up=r["positive"],months_down=r["negative"],months_hit=r["hits"],
                   months_paid=r["paid_full"],months_some=r["paid_some"],max_paid_run=r["streak"],
                   peak=usd(r["high"]),marked_decline_usd=usd(r["usd"]),max_decline_ppm=r["ppm"],
                   excess=r["excess"],best_symbol=r["best_asset"],best_sum=usd(r["best_total"]) if c!="draw"else "",
                   best_sale=usd(r["max_sale"])if c!="draw" else "",
                   after_best_asset_net=(usd(r["net"]-max(0,r["best_total"]))if c!="draw"else ""),
                   after_best_sale_net=(usd(r["net"]-max(0,r["max_sale"]))if c!="draw"else ""),
                   hindsight_omission=r["exclusion"])
                if p in PRIMARY:
                    campaign.append(a)
                    hist=chron[p,b,c]
                    for i in range(0,len(hist),12):
                        k=min(12,len(hist)-i)
                        z=block(hist,i,k)
                        years.append(dict(period=p,bp=b,case=c,start=z["month0"],end=z["month11"],months=k,
                            opening=usd(z["starting_settled"]),opening_mark=usd(z["starting_marked"]),
                            closed=usd(z["realized_net"]),paid=usd(z["paid"]),retained=usd(z["ending_settled"]),
                            marked=usd(z["ending_marked"]),marked_change_plus_paid=usd(z["change_marked_incl_paid"]),
                            sales=z["sales"],hit_months=z["hit_months"],paid_months=z["paid_months"]))
                else:
                    fresh.append(a)
                    z=clock[p,b,c]
                    sides.append(dict(start=p,end=z["month11"],bp=b,case=c,fresh_delta=usd(r["net"]),
                         fresh_paid=usd(r["paid"]),fresh_end_cash=usd(r["cash"]),fresh_full=r["paid_full"],
                         continuous_open=usd(z["starting_settled"]),continuous_final=usd(z["ending_settled"]),
                         continuous_closed=usd(z["realized_net"]),continuous_paid=usd(z["paid"]),
                         continuous_start_marked=usd(z["starting_marked"]),continuous_final_marked=usd(z["ending_marked"]),
                         continuous_change_marked_plus_paid=usd(z["change_marked_incl_paid"]),
                         continuous_sales=z["sales"],continuous_hit_months=z["hit_months"],
                         continuous_paid_months=z["paid_months"]))
    return campaign,fresh,years,sides
def main(create):
    files,mat,chron=fetch();clock=checks(chron)
    groups=collect(mat,clock)
    outputs=financial(mat,chron,clock)
    receipts={name+".csv":out(name+".csv",t,create) for name,t in zip(("Paths","Starts","Years","Windows"),outputs)}
    receipts["Summary.json"]=save("Summary.json",groups,create)
    # Prior aggregate explains why the stressed small account stops taking fixed-size entries.
    past=json.loads(read(SOURCE/"Computed.json","7b64909797b068d96a8b087e81ab186f299bc7e11333ce3da026eac7ee7f6b04"))
    denials=frombytes(read(SOURCE/"Declined.csv",past["Declined.csv"]))
    delayed=[r for r in denials if r["mode"]=="Keep"and not r["excluded"]and r["cost"]=="stress"and r["window"]=="later"]
    require(len(delayed)>0 and (620000+12400)*10>int(delayed[0]["settled"]),"earlier withdrawal")
    record={"reader":sha(read(HOME/'compile_study.py')),"controls":INDEPENDENT,"inputs":[FIRST,PAYOUT,CYCLE],
        "original_denials":{"digest":past["Declined.csv"],"count":len(delayed),"first":delayed[0]},
        "compared_rolling_fields":720*12,"outputs":receipts}
    print("summary",save("Compiled.json",record,create))
    for c in EX:
        x=groups[f"20/{c}"]
        print(c,x["annual"]["count"],x["highest"],x["lowest"],x["rolling_net"],x["rolling_gain"],
              x["after_2020"],x["greater_than_hold"],x["withdraw_winner"],x["rolling_payout"])
if __name__=="__main__":
    interpreter()
    require(sys.argv[1]in("compute","check"),"explicit stage")
    main(sys.argv[1]=="compute")
