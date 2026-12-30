"""PIP-440. Keep the original nominee. Commit to the holding period before entry."""
from collections import Counter,defaultdict
from datetime import UTC,datetime
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR, localcontext, getcontext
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
ROOT=HOME.parents[2]/"progress50"
PLAN=TEAM/"Plan.md"
R47=ROOT/"ideas/round47"
RELEASE=R47/"Release.json"
CHOICES=R47/"breadth/Choices.csv"
SCHEDULE=TEAM/"breadth/Schedule.csv"
SCHEDULE_CERT=SCHEDULE.with_name("Receipt.json")
HOURS=TEAM/"recovery/Hours.csv"
CERT=HOURS.with_name("Receipt.json")
RULES=ROOT.parent/"teams/quantity_hold/Rules.json"
OLD=ROOT/"ideas/round31/retest/primary.py"
PINS={
    PLAN:"2f119085be8247023607919b927adcd4301deb439901a97d8360056c38d910a6",
    OLD:"4187c195cab174b14b9de0450aee78e2ab1452192146a3e1fa3b0cb2a127d248",
}
DEFERRED={
    ROOT/"ideas/round59/Release.json":"09f63cce64821517ecc59f7d1270107cc8d2c279e23c6274203647d68d0feed3",
    CHOICES:"a6f95f569a17602519bd9ffe4b01dce407a70d57da38c93bf716b7fa827691e7",
    RELEASE:"c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c",
    RULES:"92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e",
    ROOT/"source/Accounts.csv":"6cbf4b86f02b315da5ca07309f7604668a5e5f1be5b58ed8fcc8a8d23534c112",
    R47/"retest/Accounts.csv":"d3da2a1e828f38492ec720f936d6cf9aab210b0e8a2243e4ac1ee913d9c7b152",
}
H=3600
ENTRY=H
HOLDS=(24,72)
CAP,FLOOR=D(".62"),D(".42")
UP,DOWN,STOP=D("1.001"),D(".999"),D(".85")
SOLD="entry exit reason units buy sell debit credit net gross".split()


class Unpriced(ValueError):
    def __init__(self,message,debit=D(0)):
        self.debit=debit
        super().__init__(message)


def stamp(t):
    return datetime.fromtimestamp(t,UTC).strftime("%Y-%m-%dT%H:%MZ")


def number(data, name):
    try:
        x=D(data[name])
    except (ArithmeticError, KeyError, ValueError, TypeError) as e:
        raise Unpriced("absent "+name) from e
    if not x.is_finite():
        raise Unpriced("nonfinite "+name)
    return x


def price(hours,t,field):
    try:
        x=number(hours[t],field)
    except (KeyError,Unpriced) as e:
        raise Unpriced(stamp(t)+" missing "+field) from e
    if x<=0:
        raise Unpriced(stamp(t)+" invalid "+field)
    return x


def rules(rule):
    return {k:number(rule,k) for k in ("minimum","maximum","step","tick","quote_min","quote_max","min_funds")}


def ticked(raw,r,buy=False):
    t=r["tick"]
    rounding=ROUND_CEILING if buy else ROUND_FLOOR
    return (raw*(UP if buy else DOWN)/t).to_integral_value(rounding=rounding)*t


def valid(q,px,r):
    return (px>0 and r["minimum"]<=q<=r["maximum"] and q%r["step"]==0 and
            max(r["quote_min"],r["min_funds"])<=q*px<=r["quote_max"])


def fit(cap,ref,rule,micro):
    with localcontext() as ctx:
        ctx.prec=50
        cap,ref,r,x=D(cap),D(ref),rules(rule),D(micro)/1000000
        if not ref.is_finite() or ref<=0:
            raise Unpriced("invalid order reference")
        if cap<FLOOR*UP+x:
            return None
        buy=ticked(ref,r,True)
        step=r["step"]
        q=((cap-x)//(buy*step*UP))*step
        cost=q*buy*UP+x
        assert cost<=cap<cost+step*buy*UP
        if q*buy<FLOOR or not valid(q,buy,r) or not valid(q,ticked(buy*STOP,r),r):
            return None
        return dict(units=q,buy=buy,debit=cost)


def proceeds(q,raw,r,micro):
    sell=ticked(raw,r)
    if not valid(q,sell,r):
        raise Unpriced("invalid sale or interim mark")
    return sell,q*sell*DOWN-D(micro)/1000000


def epoch(s):
    t=int(datetime.fromisoformat(s).timestamp())
    assert stamp(t)==s and t%H==0
    return t


def duration(symbol,rising):
    assert isinstance(symbol,str) and type(rising) is int and 0<=rising<=7
    if not symbol:
        return 0
    assert rising>=4
    return 72 if rising==7 else 24


def held(hold):
    assert type(hold) is int and hold in HOLDS
    return hold*H


def appointment(value):
    symbol,hold=value
    assert isinstance(symbol,str) and type(hold) is int
    assert hold in (HOLDS if symbol else (0,))
    return symbol,hold


def eligible(d,end,hold):
    return d+ENTRY+held(hold)<end


def evaluate(d,cap,rule,hours,micro,hold):
    """Use D-1 close, then D+1 opening and the precommitted 24 or 72 held hours."""
    expiry=d+ENTRY+held(hold)
    assert 0<=cap<=CAP and micro in (0,200)
    r=rules(rule)
    if not fit(cap,price(hours,d-H,"close"),r,micro):
        return "close",None
    e=d+ENTRY
    opening=price(hours,e,"open")
    ticket=fit(cap,opening,r,micro)
    if ticket is None:
        return "open",None
    q,buy,debit=(ticket[k] for k in ("units","buy","debit"))
    try:
        for t in range(e,expiry,H):
            if price(hours,t,"low")<=buy*STOP:
                raw=min(price(hours,t,"open"),buy*STOP)
                reason="stop"
                break
            proceeds(q,price(hours,t,"close"),r,micro)
        else:
            t=expiry
            raw=price(hours,t,"open")
            reason="time"
        sell,credit=proceeds(q,raw,r,micro)
    except Unpriced as err:
        raise Unpriced(str(err),debit) from err
    assert FLOOR<=q*buy<debit<=cap
    assert e<=t<=expiry and (reason=="time")== (t==expiry)
    net=credit-debit
    gross=q*(raw-opening)
    assert net<=gross
    return "ok",dict(entry=stamp(e),exit=stamp(t),reason=reason,units=q,buy=buy,
                     sell=sell,debit=debit,credit=credit,net=net,gross=gross)


class Prices:
    def __init__(self,book,rules):
        self.book,self.rules=book,rules
        self.cache={}
        self.new=[]
        self.log=[]

    def lookup(self,info,d,cap,hold):
        f,m,s=info["feed"],info["micro"],info["symbol"]
        assert info["decision"]==stamp(d)
        held(hold)
        key=f,m,d,s,cap,hold
        prior=key in self.cache
        if not prior:
            try:
                status,sale=evaluate(d,cap,self.rules[s],self.book.get((f,s),{}),m,hold)
                problem=None
            except Unpriced as err:
                status,sale=("unresolved" if err.debit else "missing"),None
                problem=(str(err),err.debit)
            self.cache[key]=status,sale,problem
            fields=sale if sale else dict.fromkeys(SOLD,"")
            if problem and problem[1]:
                fields["debit"]=problem[1]
            self.new.append(dict(**info,cap=cap,status=status,**fields))
        status,sale,problem=self.cache[key]
        used=("withheld" if problem else "shared_day" if prior else "computed")
        self.log.append(dict(**info,cap=cap,status=status,used=used,stock_prior=0,
                             shared_prior=0,shared_origin="",calculated=int(not prior),repeated=int(prior)))
        if problem:
            raise Unpriced(*problem)
        return status,sale,used


def summary(base, sales, states, problem, control):
    cash = peak = D(8)
    best = gross = draw = D(0)
    earned = Counter()
    for sale in sales:
        cash += sale["net"]
        assert cash == sale["settled"] >= 0
        peak = max(peak, cash)
        draw = max(draw, peak-cash)
        best = max(best, sale["net"])
        earned[sale["symbol"]] += sale["net"]
        gross += sale["gross"]
    top = max([D(0), *earned.values()])
    name = min((s for s in earned if top > 0 and earned[s] == top), default="")
    assert len(sales) == states["bought"] and cash == D(8)+sum(earned.values())
    debit = problem.get("debit", D(0))
    return dict(**base, sales=len(sales), cash="" if problem else cash, passive=control[1],
                no_best="" if problem else cash-best, no_asset="" if problem else cash-top,
                top="" if problem else name, missing=int(bool(problem)), unresolved=int(debit>0),
                control=control[0], positive=sum(x["net"]>0 for x in sales),
                stops=sum(x["reason"]=="stop" for x in sales), gross=gross, cost=gross+8-cash,
                drawdown=draw, refused_close=states["close"], refused_open=states["open"],
                no_zec="" if problem else cash-earned["ZEC"], outstanding_debit=debit,
                remaining_cash=cash-debit, problem=problem.get("cause", ""))


def account(start,end,key,sequence,control,prices):
    window,feed,micro=key
    base=dict(window=window,feed=feed,micro=micro)
    cash=D(8)
    pending=None
    sales,reviews=[],[]
    states=Counter()
    issue={}
    for d in [*range(start,end,6*H),end]:
        if pending is not None and epoch(pending["exit"])<d:
            cash+=pending["credit"]
            pending["settled"]=cash
            sales.append(pending)
            pending=None
        if d==end:
            if pending is not None:
                issue=dict(**base,decision=pending["decision"],symbol=pending["symbol"],
                           when=stamp(d),debit=pending["debit"],cause="unresolved_sale")
            break
        sym,hold=appointment(sequence[d])
        info=dict(**base,decision=stamp(d),symbol=sym)
        used=""
        if not sym:
            status="blank"
        elif pending is not None:
            status="busy"
        elif not eligible(d,end,hold):
            status="late"
        else:
            cap=min(CAP,cash/10)
            try:
                status,sale,used=prices.lookup(info,d,cap,hold)
            except Unpriced as err:
                assert D(0)<=err.debit<=cap
                issue=dict(**info,cause=str(err),debit=err.debit)
                cash-=err.debit
                status,used=("unresolved" if err.debit else "missing"),"withheld"
            if status=="ok":
                pending=dict(**info,**sale,settled="",cap=cap)
                assert pending["debit"]<=cap and pending["net"]==pending["credit"]-pending["debit"]
                cash-=pending["debit"]
                assert cash>=0
                status="bought"
            else:
                assert status in ("close","open","missing","unresolved")
        reviews.append(dict(**info,status=status,used=used))
        states[status]+=1
        if issue:
            break
    assert issue or len(reviews)==len(range(start,end,6*H))
    if pending is not None:
        states["bought"]-=1
    row=summary(base,sales,states,issue,control)
    assert row["remaining_cash"]==cash
    return row,sales,reviews,issue


def digest(path):
    assert path==path.resolve() and path.is_relative_to(ROOT.parent)
    with path.open("rb") as stream:
        return file_digest(stream,"sha256").hexdigest()


def lock():
    for path,sha in PINS.items():
        assert digest(path)==sha,path.name
    pins=PINS|DEFERRED|{HOME/f:digest(HOME/f) for f in ("primary.py","test.py","Tests.log")}
    return {p.relative_to(ROOT.parent).as_posix():h for p,h in pins.items()}


def coverage(calendars,end):
    grid=defaultdict(set)
    for feed,seq in calendars.items():
        for d,value in seq.items():
            s,hold=appointment(value)
            if s and eligible(d,end,hold):
                grid[feed,s].add(d-H)
                grid[feed,s].update(range(d+ENTRY,d+ENTRY+held(hold)+H,H))
    return grid


def market(rows,grid):
    book=defaultdict(dict)
    for row in rows:
        k=row["feed"],row["symbol"]
        t=epoch(row["hour"])
        assert k in grid and t in grid[k] and t not in book[k]
        o,l,c=(number(row,f) for f in ("open","low","close"))
        assert 0<l<=min(o,c)
        book[k][t]=dict(open=o,low=l,close=c)
    assert set(grid)==set(book) and all(grid[k]==book[k].keys() for k in grid)
    return book


def decisions(c,ticks,choices,rows):
    original={feed:{} for feed in c["FEEDS"]}
    for d,choice in zip(ticks,choices,strict=True):
        assert choice["decision"]==stamp(d)
        for feed in original:
            s=choice[feed]
            assert s in ("",*c["NAMES"])
            original[feed][d]=s
    calendars={feed:{} for feed in original}
    order=((f,d) for f in original for d in ticks)
    for (f,d),r in zip(order,rows,strict=True):
        assert r["feed"]==f and r["decision"]==stamp(d)
        symbol=original[f][d]
        assert r["symbol"]==symbol and r["rising"] in tuple("01234567")
        hold=duration(symbol,int(r["rising"]))
        assert r["hours"]==(str(hold) if symbol else "")
        calendars[f][d]=(symbol,hold)
    for seq in calendars.values():
        assert {hold for s,hold in seq.values() if s}==set(HOLDS)
    return calendars


def load(c,parent,tape,cert,schedule,schedule_cert):
    for path,pin in ((TEAM/"Freeze.json",parent),(HOURS,tape),(CERT,cert),
                     (SCHEDULE,schedule),(SCHEDULE_CERT,schedule_cert),*DEFERRED.items()):
        assert digest(path)==pin,path.name
    original=json.loads(RELEASE.read_bytes())["files"]
    assert original["breadth/Choices.csv"]==DEFERRED[CHOICES]
    assert original["retest/Accounts.csv"]==original["Accounts.csv"]==DEFERRED[R47/"retest/Accounts.csv"]
    receipt=json.loads(CERT.read_bytes())
    assert receipt["plan"]==PINS[PLAN] and receipt["release"]==DEFERRED[RELEASE]
    assert receipt["choices"]==DEFERRED[CHOICES] and receipt["files"]["Hours.csv"]==tape
    assert receipt["release_72h"]==DEFERRED[ROOT/"ideas/round59/Release.json"]
    assert receipt["schedule"]==schedule
    assert not any(receipt[k] for k in ("missing","invalid","duplicates","conflicts","unmatched"))
    checked=json.loads(SCHEDULE_CERT.read_bytes())
    assert not checked["missing"] and not checked["duplicates"]
    assert checked["files"]["Schedule.csv"]==schedule
    ticks=range(c["START"]["full"],c["END"],6*H)
    assert len(ticks)==1948 and ticks[-488]==c["START"]["restart"]
    calendars=decisions(c,ticks,c["read"](CHOICES),c["read"](SCHEDULE))
    controls=c["controls"]()
    baseline={}
    for r in c["read"](R47/"retest/Accounts.csv"):
        key=r["window"],r["feed"],int(r["micro"])
        assert key in controls and key not in baseline
        assert not int(r["missing"]) and not int(r["unresolved"]) and not D(r["outstanding_debit"])
        assert controls[key]==(D(r["control"]),D(r["passive"]))
        assert D(r["cash"])==D(r["remaining_cash"]) and D(r["cash"]).is_finite()
        baseline[key]=D(r["cash"])
    assert baseline.keys()==controls.keys() and len(controls)==8
    grid=coverage(calendars,c["END"])
    assert sum(map(len,grid.values()))==receipt["rows"]
    book=market(c["read"](HOURS),grid)
    terms=json.loads(RULES.read_bytes())
    assert set(terms)==set(c["NAMES"])
    for r in terms.values():
        assert all(v>0 for v in rules(r).values())
    return calendars,controls,baseline,Prices(book,terms),receipt["rows"]


def run(c,parent,tape,cert,schedule,schedule_cert):
    calendars,controls,baseline,prices,n=load(c,parent,tape,cert,schedule,schedule_cert)
    data={"Accounts":[], "Sales":[], "Reviews":[]}
    tests,issues,comparison={},[],{}
    for key in c["CASES"]:
        window,feed,micro=key
        a,sold,reviews,problem=account(c["START"][window],c["END"],key,calendars[feed],controls[key],prices)
        data["Accounts"].append(a)
        data["Sales"].extend(sold)
        data["Reviews"].extend(reviews)
        if problem:
            issues.append(problem)
        checks=dict(complete=not problem,cash=not problem and a["cash"]>8,
                    passive=not problem and a["cash"]>a["passive"],
                    control=not problem and a["cash"]>a["control"])
        if window=="full":
            checks.update(sales=len(sold)>=100,no_best=not problem and a["no_best"]>8,
                          no_asset=not problem and a["no_asset"]>8)
        case="|".join(map(str,key))
        tests[case]=checks
        comparison[case]=dict(original=baseline[key],difference="" if problem else a["cash"]-baseline[key])
    assert len(data["Accounts"])==8 and (issues or len(data["Reviews"])==9744)
    assert sum(a["sales"] for a in data["Accounts"])==len(data["Sales"])
    assert len(prices.new)==len(prices.cache)==sum(r["calculated"] for r in prices.log)
    uses=Counter(r["used"] for r in data["Reviews"] if r["used"])
    assert uses==Counter(r["used"] for r in prices.log)
    for row in prices.log:
        d=epoch(row["decision"])
        sym,hold=calendars[row["feed"]][d]
        assert row["symbol"]==sym and eligible(d,c["END"],hold)
    receipt=dict(freeze=digest(HOME/"Freeze.json"),parent=parent,plan=PINS[PLAN],
                 schedule=schedule,schedule_receipt=schedule_cert,
                 choices=DEFERRED[CHOICES],prior_release=DEFERRED[RELEASE],
                 control_source=DEFERRED[ROOT/"source/Accounts.csv"],controls=8,reused_controls=True,
                 rules=DEFERRED[RULES],hours=tape,coverage_receipt=cert,verified_hours=n,
                 pricing=uses,new_keys=len(prices.new),usage_rows=len(prices.log),problems=issues,
                 sizes={k:len(rows) for k,rows in data.items()},gates=tests,prior_comparison=comparison,
                 numerical_pass=all(all(check.values()) for check in tests.values()))
    return data,prices.new,prices.log,receipt


def save(name,raw):
    with (HOME/name).open("xb") as stream:
        stream.write(raw)
    assert (HOME/name).read_bytes()==raw
    return digest(HOME/name)


def main():
    mode,*args=sys.argv[1:]
    pins=lock()
    c=runpy.run_path(str(OLD))
    assert H==c["H"] and SOLD==c["LOT_FIELDS"]
    locked=c["packed"](pins)
    if mode=="seal" and not args:
        print(save("Freeze.json",locked))
        return
    assert mode=="save" and len(args)==5 and locked==(HOME/"Freeze.json").read_bytes()
    for name in ("Accounts.csv","Sales.csv","Reviews.csv","New.csv","Usage.csv","Receipt.json"):
        assert not (HOME/name).exists()
    data,new,usage,receipt=run(c,*args)
    table=c["csv_bytes"]
    receipt["files"]={k+".csv":save(k+".csv",table(rows,c["HEAD"] if k=="Sales" else None))
                      for k,rows in data.items()}
    fields=c["IDENTITY"]+["cap","status"]+SOLD
    receipt["new_hash"]=save("New.csv",table(new,fields))
    keys=c["IDENTITY"]+["cap","status","used","stock_prior","shared_prior","shared_origin","calculated","repeated"]
    receipt["usage_hash"]=save("Usage.csv",table(usage,keys))
    print(save("Receipt.json",c["packed"](receipt)))
    print(receipt["sizes"],receipt["pricing"],receipt["new_keys"],receipt["problems"])


if __name__=="__main__":
    main()
