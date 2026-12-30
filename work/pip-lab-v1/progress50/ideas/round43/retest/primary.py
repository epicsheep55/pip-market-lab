"""PIP-377. One hypothetical qualification, one actual lot, at most one extension."""
from collections import Counter, defaultdict
from decimal import Decimal as D, getcontext
from hashlib import file_digest
from pathlib import Path
import json
import runpy
import sys

if not (__debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode
        and sys.flags.isolated and sys.flags.no_site):
    raise RuntimeError("Use Python 3.12 -B -I -S")
getcontext().prec=50
HOME=Path(__file__).resolve().parent
TEAM=HOME.parent
ROOT=HOME.parents[2]
PLAN=TEAM/"Plan.md"
SOURCE=ROOT/"source/Picks.csv"
PRICES=ROOT/"robustness/round29/Prices.json"
LOTS=PRICES.with_name("Opportunities.csv")
HOURS=TEAM/"breadth/Hours.csv"
HELD=TEAM/"recovery/Held.csv"
RULES=ROOT.parent/"teams/quantity_hold/Rules.json"
OLD=ROOT/"ideas/round31/retest/primary.py"
LEDGERS={
    "source/Sales.csv":"36a1ac9e7ba66f92f423a8553ded63f8b64b7f019ea743fba7a17ab646b3abb2",
    "continuation/Sales.csv":"7846906e047715d9b6daff3ceb7a7aa42ca9ac6249b90a2e9be1e827aba391e4",
    "feasible/Sales.csv":"74ab84d5af237b6bece50a836f07a043a779b0a0f9bf28086cadd36f58ba72c7",
    "continuation/Missing-sales.csv":"c5b73975c86d88cc96a7088a4d75f853c19627356424871b62ebd0934d41a968",
}
PINS={
    PLAN:"b8e8e543ac59a32b2f1142ba5d227cad91103e2f09e6bee2f7366457b74defee",
    OLD:"4187c195cab174b14b9de0450aee78e2ab1452192146a3e1fa3b0cb2a127d248",
    SOURCE:"25300349d5f50a91ab4ef2e4db39c98424e913425439aa3331cd031a665ed993",
    ROOT/"source/Accounts.csv":"6cbf4b86f02b315da5ca07309f7604668a5e5f1be5b58ed8fcc8a8d23534c112",
    LOTS:"058810009ddc34bb5390eafcdfae873d9b79ba578a3566567a8ccb5b1f22f03e",
    PRICES:"9b59f2594d601525fcf53face2855a880f8b5b3f823ca1fdea61daff40dcfd42",
    RULES:"92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e",
    **{ROOT/p:h for p,h in LEDGERS.items()},
}
sys.path.insert(0,str(HOME))
from renew import CAP,H,Unpriced,evaluate,original,same,stamp


def digest(path):
    assert path==path.resolve() and path.is_relative_to(ROOT.parent)
    with path.open("rb") as f:
        return file_digest(f,"sha256").hexdigest()


def method():
    for path,pin in PINS.items():
        assert digest(path)==pin,path.name
    files=(*PINS,*(HOME/f for f in ("primary.py","renew.py","test.py","Tests.log","Schema.md")))
    return {file.relative_to(ROOT.parent).as_posix():digest(file) for file in files}


def account(c,key,picks,control,quotes,book,rules,cache,held):
    window,feed,micro=key
    start,end=c["START"][window],c["END"]
    calendar={d:r[feed] for d,r in picks}
    base=dict(window=window,feed=feed,micro=micro)
    cash=peak=D(8)
    gross=draw=best=outstanding=D(0)
    gains,states=Counter(),Counter()
    sales,reviews,renewals=[],[],[]
    pending=None
    problem={}
    uses=cache["uses"]
    for d,row in [*picks,(end,None)]:
        if d<start:
            continue
        if pending is not None and c["epoch"](pending["exit"])<d:
            cash+=pending["credit"]
            pending["settled"]=cash
            gain=pending["net"]
            gains[pending["symbol"]]+=gain
            gross+=pending["gross"]
            best=max(best,gain)
            peak=max(peak,cash)
            draw=max(draw,peak-cash)
            sales.append(pending)
            pending=None
            outstanding=D(0)
        if d==end:
            if pending is not None:
                problem=dict(**base,cause="missing_exit",debit=outstanding)
            break
        s=row[feed]
        info=dict(**base,decision=stamp(d),symbol=s)
        used=""
        if not s:
            status="blank"
        elif pending is not None:
            status="busy"
        elif d+25*H>=end:
            status="late"
        else:
            lot=feed,micro,d,s
            cap=min(CAP,cash/10)
            daykey=lot+(cap,)
            fresh=calendar.get(d+18*H,"")
            try:
                if cap==CAP:
                    if lot not in quotes:
                        raise Unpriced("missing checked appointment")
                    daily=quotes[lot]
                    status,used=daily["status"],daily["origin"]
                elif daykey in cache["first"]:
                    status,daily=cache["first"][daykey]
                    used="shared_day"
                else:
                    used="computed"
                    status,daily=original(d,s,cap,rules[s],book[feed,s],micro)
                    cache["first"][daykey]=(status,daily)
                    fields={k:daily[k] if daily else "" for k in
                            "entry exit reason units buy sell debit credit net gross".split()}
                    cache["new"].append(dict(**info,cap=cap,status=status,**fields))
                if status=="ok":
                    status="bought"
                    outstanding=D(daily["debit"])
                    assert D(".42")<=D(daily["units"])*D(daily["buy"])<outstanding<=cap<=cash/10
                    cash-=outstanding
                    shadow_cap=min(CAP,cash/10)
                    shadow=None
                    if (daily["exit"]>=stamp(d+24*H) and d+49*H<end and fresh==s
                            and shadow_cap==CAP):
                        repeat=(feed,micro,d+18*H,s)
                        if repeat not in quotes:
                            raise Unpriced("missing checked repeat")
                        shadow=quotes[repeat]["status"]
                    outcome=daykey+(shadow_cap,)
                    if outcome not in cache["exits"]:
                        result=evaluate(d,daily,rules[s],book[feed,s],micro,fresh,cash,end,shadow)
                        cache["exits"][outcome]=result
                    else:
                        uses["repeat_result"]+=1
                    sale,renewal=cache["exits"][outcome]
                    assert renewal["cap"]==shadow_cap and renewal["fresh"]==fresh
                    if renewal["status"] in ("close","open","extended"):
                        uses["repeat_sized" if shadow is None else "repeat_checked"]+=1
                    if renewal["status"]=="extended" and sale["exit"]>=stamp(d+25*H):
                        if cap==CAP and lot in held:
                            prior=held[lot]
                            same(prior,sale)
                            sale={k:D(prior[k]) if isinstance(v,D) else prior[k] for k,v in sale.items()}
                            uses["held_reused"]+=1
                        else:
                            uses["held_checked"]+=1
                    assert sale["debit"]==outstanding and sale["units"]==D(daily["units"])
                    assert sale["credit"]-outstanding==sale["net"]<=sale["gross"]
                    assert sale["entry"]==stamp(d+H) and stamp(d+H)<=sale["exit"]<=stamp(d+49*H)
                    pending=dict(**info,**sale,settled="",cap=cap)
                    renewals.append(dict(**info,**renewal))
                else:
                    assert status in ("close","open")
            except Unpriced as error:
                if not outstanding and getattr(error,"debit",0):
                    outstanding=error.debit
                    cash-=outstanding
                if outstanding:
                    status="bought"
                    renewals.append(dict(**info,review=stamp(d+24*H),fresh=fresh,
                                         cap=min(CAP,cash/10),status="unresolved"))
                else:
                    status="missing"
                problem=dict(**info,cause=str(error),debit=outstanding,cap=cap)
        reviews.append(dict(**info,status=status,used=used))
        states[status]+=1
        if problem:
            break
    assert states["bought"]==len(renewals)==len(sales)+int(outstanding>0)
    assert problem or len(reviews)==(end-start)//(6*H)
    assert cash+outstanding==8+sum(gains.values())
    top=max([D(0),*gains.values()])
    name=min((s for s,g in gains.items() if g==top and top>0),default="")
    out=dict(**base,sales=len(sales),cash="" if problem else cash,passive=control[1],
             no_best="" if problem else cash-best,no_asset="" if problem else cash-top,
             top="" if problem else name,missing=int(bool(problem)),unresolved=int(outstanding>0),
             control=control[0],positive=sum(r["net"]>0 for r in sales),
             stops=sum(r["reason"]=="stop" for r in sales),gross=gross,
             cost=gross-sum(gains.values()),drawdown=draw,refused_close=states["close"],
             refused_open=states["open"],no_zec="" if problem else cash-gains["ZEC"],
             outstanding_debit=outstanding,remaining_cash=cash,problem=problem.get("cause",""))
    return out,sales,reviews,renewals,problem


def load(c):
    controls=c["controls"]()
    quotes=c["appointments"]()
    picks=[]
    wanted=set()
    for d,row in zip(range(c["START"]["full"],c["END"],6*H),c["read"](SOURCE),strict=True):
        assert stamp(d)==row["decision"]
        for feed in c["FEEDS"]:
            s=row[feed]
            assert s in ("",*c["NAMES"])
            if s and d+25*H<c["END"]:
                wanted.update((feed,m,d,s) for m in c["FEES"])
        picks.append((d,row))
    assert len(picks)==1948 and wanted==quotes.keys()
    grid=defaultdict(set)
    dates=dict(picks)
    for feed,m,d,s in wanted:
        grid[feed,s].add(d-H)
        extra=dates[d+18*H][feed]==s and d+49*H<c["END"]
        grid[feed,s].update(range(d+H,d+(50 if extra else 26)*H,H))
    book=defaultdict(dict)
    for r in c["read"](HOURS):
        k=r["feed"],r["symbol"]
        t=c["epoch"](r["hour"])
        assert t in grid[k] and t not in book[k]
        o,low,close=(D(r[f]) for f in ("open","low","close"))
        assert all(v.is_finite() for v in (o,low,close)) and 0<low<=min(o,close)
        book[k][t]=dict(open=o,low=low,close=close)
    assert set(grid)==set(book) and all(grid[k]==book[k].keys() for k in grid)
    rules=json.loads(RULES.read_bytes())
    assert set(rules)==set(c["NAMES"])
    return picks,controls,quotes,book,rules


def controls_and_held(c,quotes):
    index=defaultdict(dict)
    for r in c["read"](HELD):
        path,line=r["source"],int(r["line"])
        assert path in LEDGERS and line>=2 and line not in index[path]
        assert r["status"] in ("time","stop") and D(r["cap"])==CAP
        index[path][line]=r
    held={}
    debit,closed,net,gross=Counter(),Counter(),Counter(),Counter()
    for path in LEDGERS:
        for line,r in enumerate(c["read"](ROOT/path),2):
            if path=="source/Sales.csv" and r["mode"]=="daily" and r["signal"]==r["execution"]:
                key=r["window"],r["execution"],int(r["micro"])
                debit[key]+=D(r["debit"])
                net[key]+=D(r["net"])
                gross[key]+=D(r["gross"])
                closed[key]+=1
            if line not in index[path]:
                continue
            row=index[path][line]
            feed,m,d,s=row["feed"],int(row["micro"]),c["epoch"](row["decision"]),row["symbol"]
            lot=feed,m,d,s
            assert lot not in held and lot in quotes and quotes[lot]["status"]=="ok"
            assert feed==r.get("execution","kucoin") and r.get("period")!="early"
            assert int(r["micro"])==m and r["symbol"]==s and r["decision"]==row["decision"]
            assert r["entry"]==stamp(d+H) and row["status"]==r["reason"]
            assert int(r.get("extended",r.get("renewals","0")))>=1
            assert min((D(r["settled"])-D(r["net"]))/10,CAP)==D(r.get("cap",CAP))==CAP
            assert all(D(r[f])==D(quotes[lot][f]) for f in ("units","buy","debit"))
            t=c["epoch"](r["exit"])
            assert d+25*H<=t<=d+49*H<c["END"] and r["reason"]==("time" if t==d+49*H else "stop")
            assert D(r["credit"])-D(r["debit"])==D(r["net"])
            held[lot]=r
    assert len(held)==sum(map(len,index.values()))
    daily={}
    for r in c["read"](ROOT/"source/Accounts.csv"):
        if r["mode"]!="daily" or r["signal"]!=r["execution"]:
            continue
        key=r["window"],r["execution"],int(r["micro"])
        assert key not in daily and D(r["cash"])==8+net[key] and int(r["sales"])==closed[key]
        assert D(r["cost"])==gross[key]-net[key]
        daily[key]=dict(sales=closed[key],debits=debit[key],cost=D(r["cost"]))
    assert set(daily)==set(c["CASES"])
    return daily,held


def run(c,parent,hours,held_hash):
    assert digest(TEAM/"Freeze.json")==parent and digest(HOURS)==hours and digest(HELD)==held_hash
    certificate=json.loads(HOURS.with_name("Receipt.json").read_bytes())
    assert certificate["files"]["Hours.csv"]==hours and not certificate["missing"] and not certificate["duplicates"]
    picks,controls,quotes,book,rules=load(c)
    assert sum(map(len,book.values()))==certificate["rows"]
    daily,held=controls_and_held(c,quotes)
    cache=dict(first={},exits={},new=[],uses=Counter())
    output={label:[] for label in ("Accounts","Sales","Reviews","Renewals")}
    gates,errors,checks={},[],{}
    for key in c["CASES"]:
        a,sold,events,renewals,issue=account(c,key,picks,controls[key],quotes,book,rules,cache,held)
        output["Accounts"].append(a)
        output["Reviews"].extend(events)
        output["Renewals"].extend(renewals)
        for sale in sold:
            lot=key[1],key[2],c["epoch"](sale["decision"]),sale["symbol"]
            if sale["cap"]==CAP:
                old=quotes[lot]
                if sale["exit"]==old["exit"] and sale["reason"]==old["reason"]:
                    sale=c["original_fields"](sale,quotes)
                else:
                    sale=sale|{f:old[f] for f in ("units","buy","debit")}
            output["Sales"].append(sale)
        if issue:
            errors.append(issue)
        total=sum((r["debit"] for r in sold),D(0))
        passed=dict(complete=not issue,cash=not issue and a["cash"]>8,
                    passive=not issue and a["cash"]>a["passive"],
                    control=not issue and a["cash"]>a["control"])
        if key[0]=="full":
            passed.update(sales=len(sold)>=100,no_best=not issue and a["no_best"]>8,
                          no_asset=not issue and a["no_asset"]>8,
                          fewer_sales=not issue and len(sold)<daily[key]["sales"],
                          lower_debits=not issue and total<daily[key]["debits"],
                          lower_cost=not issue and a["cost"]<daily[key]["cost"])
        case="|".join(map(str,key))
        gates[case]=passed
        checks[case]=dict(debits=total,daily=daily[key])
    assert errors or len(output["Reviews"])==9744
    assert len(output["Sales"])==sum(r["sales"] for r in output["Accounts"])
    assert len(output["Renewals"])==len(output["Sales"])+sum(r["unresolved"] for r in output["Accounts"])
    counts=Counter(r["status"] for r in output["Renewals"])
    uses=Counter(r["used"] for r in output["Reviews"] if r["used"])
    reasons=Counter(r["reason"] for r in output["Sales"])
    result=dict(freeze=digest(HOME/"Freeze.json"),parent=parent,plan=PINS[PLAN],schedule=PINS[SOURCE],
                opportunities=PINS[LOTS],hours=hours,held=held_hash,rules=digest(RULES),controls=8,
                reused_controls=True,new_keys=len(cache["new"]),checked=len(quotes),held_keys=len(held),
                pricing=uses,renewals=counts,reasons=reasons,turnover=checks,usage=cache["uses"],
                unique_assessed=len(cache["exits"]),problems=errors,
                sizes={name:len(t) for name,t in output.items()},gates=gates,
                numerical_pass=all(all(g.values()) for g in gates.values()))
    return output,cache["new"],result


def write(name,body):
    with (HOME/name).open("xb") as stream:
        stream.write(body)
    assert (HOME/name).read_bytes()==body
    return digest(HOME/name)


def main():
    mode,*args=sys.argv[1:]
    pins=method()
    c=runpy.run_path(str(OLD))
    sealed=c["packed"](pins)
    if mode=="seal" and not args:
        print(write("Freeze.json",sealed))
        return
    assert mode=="save" and len(args)==3 and (HOME/"Freeze.json").read_bytes()==sealed
    for name in ("Accounts.csv","Sales.csv","Reviews.csv","Renewals.csv","New.csv","Receipt.json"):
        assert not (HOME/name).exists()
    output,new,result=run(c,*args)
    fields={"Sales":c["HEAD"],"Renewals":c["IDENTITY"]+["review","fresh","cap","status"]}
    result["files"]={k+".csv":write(k+".csv",c["csv_bytes"](r,fields.get(k))) for k,r in output.items()}
    result["new_hash"]=write("New.csv",c["csv_bytes"](new,c["IDENTITY"]+["cap","status"]+c["LOT_FIELDS"]))
    print(write("Receipt.json",c["packed"](result)))
    print(result["sizes"],result["renewals"],result["usage"],result["problems"])


if __name__=="__main__":
    main()
