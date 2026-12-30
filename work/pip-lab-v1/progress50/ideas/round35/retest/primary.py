"""PIP-351: a single funded replay of the original matched nominations."""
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
getcontext().prec = 50
HOME = Path(__file__).resolve().parent
TEAM = HOME.parent
ROOT = HOME.parents[2]
PLAN = TEAM / "Plan.md"
SOURCE = ROOT / "source/Picks.csv"
PRICES = ROOT / "robustness/round29/Prices.json"
LOTS = PRICES.with_name("Opportunities.csv")
HOURS = TEAM / "breadth/Hours.csv"
RULES = ROOT.parent / "teams/quantity_hold/Rules.json"
OLD = ROOT / "ideas/round31/retest/primary.py"
PINS = {
    PLAN:"db41eb07bb98961b8c495f9df7e834b2f15f871f6d47cdd0a67b79103bdea164",
    OLD:"4187c195cab174b14b9de0450aee78e2ab1452192146a3e1fa3b0cb2a127d248",
    SOURCE:"25300349d5f50a91ab4ef2e4db39c98424e913425439aa3331cd031a665ed993",
    ROOT / "source/Accounts.csv":"6cbf4b86f02b315da5ca07309f7604668a5e5f1be5b58ed8fcc8a8d23534c112",
    LOTS:"058810009ddc34bb5390eafcdfae873d9b79ba578a3566567a8ccb5b1f22f03e",
    PRICES:"9b59f2594d601525fcf53face2855a880f8b5b3f823ca1fdea61daff40dcfd42",
}
CAP = D(".62")
sys.path.insert(0,str(HOME))
from exit_rule import evaluate, Unpriced, stamp, H


def digest(path):
    assert path==path.resolve() and path.is_relative_to(ROOT.parent)
    with path.open("rb") as f:
        return file_digest(f,"sha256").hexdigest()


def method():
    for path, pin in PINS.items():
        assert digest(path)==pin,path.name
    files = (HOME/"primary.py",HOME/"test.py",HOME/"exit_rule.py",*PINS)
    return {path.relative_to(ROOT).as_posix():digest(path) for path in files}


def loaders():
    assert digest(OLD)==PINS[OLD]
    return runpy.run_path(str(OLD))


def load(c):
    assert digest(RULES)=="92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e"
    controls = c["controls"]()
    quotes = c["appointments"]()
    picks = []
    wanted = set()
    for d, row in zip(range(c["START"]["full"],c["END"],6*H),c["read"](SOURCE),strict=True):
        assert stamp(d)==row["decision"]
        for feed in c["FEEDS"]:
            s = row[feed]
            assert s in ("",*c["NAMES"])
            if s and d+25*H<c["END"]:
                wanted.update((feed,m,d,s) for m in c["FEES"])
        picks.append((d,row))
    assert len(picks)==1948 and wanted==quotes.keys()
    grid = defaultdict(set)
    for (feed,m,d,s),q in quotes.items():
        if q["status"]=="ok":
            grid[feed,s].update(range(d+H,d+26*H,H))
    book = defaultdict(dict)
    for r in c["read"](HOURS):
        k = r["feed"],r["symbol"]
        t = c["epoch"](r["hour"])
        assert t in grid[k] and t not in book[k]
        o,low,close = (D(r[f]) for f in ("open","low","close"))
        assert all(v.is_finite() for v in (o,low,close)) and 0<low<=min(o,close)
        book[k][t] = dict(open=o,low=low,close=close)
    assert set(grid)==set(book) and all(grid[k]==book[k].keys() for k in grid)
    rules = json.loads(RULES.read_bytes())
    assert set(rules)==set(c["NAMES"])
    return picks,controls,quotes,book,rules


def account(c,key,picks,control,quotes,book,rules,cache):
    window,feed,micro = key
    start,end = c["START"][window],c["END"]
    base = dict(window=window,feed=feed,micro=micro)
    cash = peak = D(8)
    gross = draw = best = D(0)
    gains, states = Counter(),Counter()
    sales, reviews, assessments = [],[],[]
    pending = None
    problem = {}
    outstanding = D(0)
    for d,row in [*picks,(end,None)]:
        if d<start:
            continue
        if pending is not None and c["epoch"](pending["exit"])<d:
            cash += pending["credit"]
            pending["settled"] = cash
            pending["cap"] = CAP
            gain = pending["net"]
            gains[pending["symbol"]] += gain
            gross += pending["gross"]
            best = max(best,gain)
            peak = max(peak,cash)
            draw = max(draw,peak-cash)
            sales.append(pending)
            pending = None
            outstanding = D(0)
        if d==end:
            if pending is not None:
                problem = dict(**base,cause="missing_exit",debit=outstanding)
            break
        s = row[feed]
        info = dict(**base,decision=stamp(d),symbol=s)
        used = ""
        if not s:
            status = "blank"
        elif pending is not None:
            status = "busy"
        elif d+25*H>=end:
            status = "late"
        elif cash/10<CAP:
            status = "lower_cap"
            problem = dict(**info,cause=status,cap=cash/10,debit=D(0))
        else:
            lot = feed,micro,d,s
            ref = quotes.get(lot)
            if ref is None:
                status = "missing"
                problem = dict(**info,cause="missing_entry",debit=D(0))
            else:
                status,used = ref["status"],ref["origin"]
                if status=="ok":
                    status = "bought"
                    outstanding = D(ref["debit"])
                    assert D(".42") <= D(ref["units"])*D(ref["buy"]) < outstanding <= CAP <= cash/10
                    cash -= outstanding
                    try:
                        if lot not in cache:
                            cache[lot] = evaluate(d,ref,rules[s],book[feed,s],micro)
                        sale, assessment = cache[lot]
                        assert sale["debit"]==outstanding and sale["units"]==D(ref["units"])
                        assert sale["credit"]-outstanding==sale["net"]<=sale["gross"]
                        assert sale["entry"]==stamp(d+H) and stamp(d+H)<=sale["exit"]<=stamp(d+25*H)
                        if sale["reason"]=="early":
                            assert assessment["status"]=="request" and sale["exit"]==stamp(d+8*H)
                        pending = dict(**info,**sale)
                        assessments.append(dict(**info,**assessment))
                    except Unpriced as error:
                        problem = dict(**info,cause=str(error),debit=outstanding)
                        assessments.append(dict(**info,status="unresolved",close="",estimate=""))
                else:
                    assert status in ("close","open")
        reviews.append(dict(**info,status=status,used=used))
        states[status]+=1
        if problem:
            break
    assert states["bought"]==len(assessments)==len(sales)+int(outstanding>0)
    assert problem or len(reviews)==(end-start)//(6*H)
    assert cash+outstanding==8+sum(gains.values())
    top = max([D(0),*gains.values()])
    name = min((s for s,g in gains.items() if g==top and top>0),default="")
    out = dict(**base,sales=len(sales),cash="" if problem else cash,passive=control[1],
               no_best="" if problem else cash-best,no_asset="" if problem else cash-top,
               top="" if problem else name,missing=int(bool(problem)),unresolved=int(outstanding>0),
               control=control[0],positive=sum(r["net"]>0 for r in sales),
               stops=sum(r["reason"]=="stop" for r in sales),gross=gross,
               cost=gross-sum(gains.values()),drawdown=draw,refused_close=states["close"],
               refused_open=states["open"],no_zec="" if problem else cash-gains["ZEC"],
               outstanding_debit=outstanding,remaining_cash=cash,problem=problem.get("cause",""))
    return out,sales,reviews,assessments,problem


def run(c,parent,hours):
    assert digest(TEAM/"Freeze.json")==parent and digest(HOURS)==hours
    receipt = json.loads((TEAM/"breadth/Receipt.json").read_bytes())
    assert receipt["files"]["Hours.csv"]==hours and not receipt["missing"] and not receipt["duplicates"]
    picks,controls,quotes,book,rules = load(c)
    assert sum(map(len,book.values()))==receipt["rows"]
    cache = {}
    output = {label:[] for label in ("Accounts","Sales","Reviews","Assessments")}
    gates,errors = {},[]
    for key in c["CASES"]:
        acct,sold,events,checks,issue = account(c,key,picks,controls[key],quotes,book,rules,cache)
        output["Accounts"].append(acct)
        output["Reviews"].extend(events)
        output["Assessments"].extend(checks)
        for sale in sold:
            if sale["reason"]=="early":
                old = quotes[key[1],key[2],c["epoch"](sale["decision"]),sale["symbol"]]
                output["Sales"].append(sale | {f:old[f] for f in ("units","buy","debit")})
            else:
                output["Sales"].append(c["original_fields"](sale,quotes))
        if issue:
            errors.append(issue)
        passed = dict(complete=not issue,cash=not issue and acct["cash"]>8,
                      passive=not issue and acct["cash"]>acct["passive"],
                      control=not issue and acct["cash"]>acct["control"])
        if key[0]=="full":
            passed.update(sales=len(sold)>=100,no_best=not issue and acct["no_best"]>8,
                          no_asset=not issue and acct["no_asset"]>8)
        gates["|".join(map(str,key))] = passed
    assert errors or len(output["Reviews"])==9744
    assert len(output["Sales"])==sum(r["sales"] for r in output["Accounts"])
    counts = Counter(r["status"] for r in output["Assessments"])
    uses = Counter(r["used"] for r in output["Reviews"] if r["used"])
    reasons = Counter(r["reason"] for r in output["Sales"])
    result = dict(freeze=digest(HOME/"Freeze.json"),parent=parent,plan=PINS[PLAN],schedule=PINS[SOURCE],
                  opportunities=PINS[LOTS],hours=hours,rules=digest(RULES),controls=8,reused_controls=True,
                  new_keys=0,checked=len(quotes),pricing=uses,assessments=counts,reasons=reasons,
                  unique_assessed=len(cache),unique_early=sum(x[0]["reason"]=="early" for x in cache.values()),
                  problems=errors,sizes={name:len(t) for name,t in output.items()},gates=gates,
                  numerical_pass=all(all(g.values()) for g in gates.values()))
    return output,result


def write(name,body):
    with (HOME/name).open("xb") as stream:
        stream.write(body)
    assert (HOME/name).read_bytes()==body
    return digest(HOME/name)


def main():
    mode,*args = sys.argv[1:]
    c = loaders()
    sealed = c["packed"](method())
    if mode=="seal" and not args:
        print(write("Freeze.json",sealed))
        return
    assert mode=="save" and len(args)==2
    assert (HOME/"Freeze.json").read_bytes()==sealed
    for name in ("Accounts.csv","Sales.csv","Reviews.csv","Assessments.csv","New.csv","Receipt.json"):
        assert not (HOME/name).exists()
    output,result = run(c,*args)
    fields = {"Sales":c["HEAD"],"Assessments":c["IDENTITY"]+["status","close","estimate"]}
    result["files"] = {k+".csv":write(k+".csv",c["csv_bytes"](r,fields.get(k))) for k,r in output.items()}
    result["new_hash"] = write("New.csv",c["csv_bytes"]([],c["IDENTITY"]+["cap","status"]+c["LOT_FIELDS"]))
    print(write("Receipt.json",c["packed"](result)))
    print(result["sizes"],result["assessments"],result["reasons"],result["problems"])


if __name__=="__main__":
    main()
