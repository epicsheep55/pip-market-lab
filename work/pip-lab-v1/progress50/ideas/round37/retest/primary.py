"""PIP-359. Feed-specific ranks, independent cash, unchanged daily appointments."""
from collections import Counter
from decimal import Decimal as D, getcontext
from hashlib import file_digest
from itertools import product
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
CHOICES=TEAM/"breadth/Choices.csv"
SOURCE=ROOT/"source"
R29=ROOT/"ideas/round29/retest/primary.py"
R31=ROOT/"ideas/round31/retest/primary.py"
RULES=ROOT.parent/"teams/quantity_hold/Rules.json"
PINS={
    PLAN:"819693394e32e5f353533e872a59458520f0894d910c050e5816bb36ce1bc1e5",
    R29:"e0f2004825e781e92931250a2fcc6681f16e6c9c4c30aa23f9a11a70938f2e07",
    R31:"4187c195cab174b14b9de0450aee78e2ab1452192146a3e1fa3b0cb2a127d248",
    ROOT/"ideas/round27/retest/primary.py":"85ad60d5e9e01985119d7cda92f91e0a603784f2fe227dd9cf2fa9c65d6c2181",
    ROOT/"ideas/round27/retest/daycache.py":"c117f6fa76b022b6aa96272b1a9bd712607e6fe06b209935796517608de16cb5",
    SOURCE/"costs.py":"96ab04fb305a6a9e2889271acafbe25ceca13dfa20f12a98c9547971d6eb316f",
    SOURCE/"Accounts.csv":"6cbf4b86f02b315da5ca07309f7604668a5e5f1be5b58ed8fcc8a8d23534c112",
    ROOT/"robustness/round29/Opportunities.csv":"058810009ddc34bb5390eafcdfae873d9b79ba578a3566567a8ccb5b1f22f03e",
    ROOT/"robustness/round29/Prices.json":"9b59f2594d601525fcf53face2855a880f8b5b3f823ca1fdea61daff40dcfd42",
}
sys.path.insert(0,str(HOME))
from pricing import LazyBook, prior, local_prices, verify_account_prices


def digest(path):
    assert path==path.resolve() and path.is_relative_to(ROOT.parent)
    with path.open("rb") as f:
        return file_digest(f,"sha256").hexdigest()


def method():
    for path,pin in PINS.items():
        assert digest(path)==pin,path.name
    files=(*PINS,HOME/"primary.py",HOME/"pricing.py",HOME/"test.py",SOURCE/"pick.py",
           ROOT/"continuation/day.py",ROOT/"continuation/fixed.py",ROOT/"timing/prices.py",
           ROOT/"timing/slots.py",ROOT/"common.py",ROOT/"score.py")
    return {p.relative_to(ROOT).as_posix():digest(p) for p in files}


def utilities():
    assert digest(R31)==PINS[R31] and digest(R29)==PINS[R29]
    r31=runpy.run_path(str(R31))
    r29=runpy.run_path(str(R29))
    r27=r29["checked_code"]()
    return r31,r29,r27


def load_prices(r29):
    for p,pin in r29["PINS"].items():
        assert digest(p)==pin,p.name
    sys.path.insert(0,str(SOURCE))
    import costs as c
    assert Path(c.__file__)==SOURCE/"costs.py"
    assert c.audit()==c.data(SOURCE/"Cost-inputs.json")
    assert c.data(SOURCE/"Receipt.json")["inputs"]==digest(SOURCE/"Cost-inputs.json")
    for folder, doc in ((SOURCE,"Receipt.json"),(r29["OLD"],"Agreement.json"),(r29["PRIOR"],"Agreement.json")):
        pins=c.data(folder/doc)["files"]
        for name in ("Accounts.csv","Sales.csv","Reviews.csv"):
            assert digest(folder/name)==pins[name],(folder.name,name)
    original=c.data(r29["BASE"]/"Receipt.json")
    assert original["files"]==c.data(r29["PRIOR"]/"Agreement.json")["files"]
    assert not original["problems"] and digest(r29["BASE"]/"New.csv")==original["new_hash"]
    assert digest(SOURCE/"Picks.csv")==c.data(SOURCE/"Choices.json")["files"]["Picks.csv"]
    assert digest(RULES)=="92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e"
    rules={s:c.v.Rule(**{k:D(x) for k,x in r.items()}) for s,r in c.data(RULES).items()}
    assert tuple(rules)==tuple(c.v.TICKERS)
    return c,rules


def schedules(r31,records):
    start,end,hour=r31["START"],r31["END"],r31["H"]
    ticks=range(start["full"],end,6*hour)
    assert len(ticks)==1948 and ticks[-488]==start["restart"]
    calendars={feed:{} for feed in r31["FEEDS"]}
    for d,row in zip(ticks,records,strict=True):
        assert row["decision"]==r31["stamp"](d)
        for feed in calendars:
            symbol=row[feed]
            assert symbol in ("",*r31["NAMES"])
            calendars[feed][d]=symbol
    return calendars


def account(c,r27,key,sequence,control,prices,market):
    window,feed,micro=key
    base=dict(window=window,feed=feed,micro=micro)
    cash=D(8)
    pending=None
    sales,reviews=[],[]
    states=Counter()
    issue={}
    for d in range(c.TIMES[window],c.U+1,6*c.H):
        if pending is not None and c.v.epoch(pending["exit"])<d:
            cash+=pending["credit"]
            pending["settled"]=cash
            sales.append(pending)
            pending=None
        if d==c.U:
            if pending is not None:
                issue=dict(**base,decision=pending["decision"],symbol=pending["symbol"],
                           when=c.v.iso(d),debit=pending["debit"],cause="unresolved_sale")
            break
        sym=sequence[d]
        info=dict(**base,decision=c.v.iso(d),symbol=sym)
        used=""
        if not sym:
            status="blank"
        elif pending is not None:
            status="busy"
        elif d+25*c.H>=c.U:
            status="late"
        else:
            cap=c.v.terms(cash)
            try:
                status,rec,used=prices.lookup(info,cash,market)
            except c.Absent as err:
                assert D(0)<=err.debit<=cap
                issue=dict(**info,when=c.v.iso(err.t),cause=err.what,debit=err.debit)
                cash-=err.debit
                status,used=("unresolved" if err.debit else "missing"),"withheld"
            if status=="ok":
                pending=dict(**info,**dict(zip(c.SOLD,rec,strict=True)),settled="",cap=cap)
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
    assert issue or len(reviews)==(c.U-c.TIMES[window])//(6*c.H)
    if pending is not None:
        states["bought"]-=1
    row=r27["summary"](base,sales,states,issue,control)
    assert row["remaining_cash"]==cash
    return row,sales,reviews,issue


def run(r31,r29,r27,parent,schedule):
    assert digest(TEAM/"Freeze.json")==parent and digest(CHOICES)==schedule
    c,rules=load_prices(r29)
    assert c.TIMES==r31["START"] and c.U==r31["END"] and c.H==r31["H"]
    assert c.TERMS==r31["FEES"] and tuple(c.SOURCES2)==r31["FEEDS"]
    calendars=schedules(r31,r31["read"](CHOICES))
    controls=r31["controls"]()
    prices,coverage=prior(c,r29,r27,rules)
    stock=len(prices.days.cache)
    data={"Accounts":[], "Sales":[], "Reviews":[]}
    tests,issues,loaded={},[],[]
    for feed in r31["FEEDS"]:
        market=LazyBook(feed,lambda name:local_prices(c,rules,name))
        for window,micro in product(c.TIMES,c.TERMS):
            key=window,feed,micro
            row,sold,reviews,problem=account(c,r27,key,calendars[feed],controls[key],prices,market)
            data["Accounts"].append(row)
            data["Sales"].extend(sold)
            data["Reviews"].extend(reviews)
            if problem:
                issues.append(problem)
            checks=dict(complete=not problem,cash=not problem and row["cash"]>8,
                        passive=not problem and row["cash"]>row["passive"],
                        control=not problem and row["cash"]>row["control"])
            if window=="full":
                checks.update(sales=len(sold)>=100,no_best=not problem and row["no_best"]>8,
                              no_asset=not problem and row["no_asset"]>8)
            tests["|".join(map(str,key))]=checks
        if market.book is not None:
            loaded.append(feed)
        del market
    assert len(data["Accounts"])==8 and (issues or len(data["Reviews"])==9744)
    assert sum(a["sales"] for a in data["Accounts"])==len(data["Sales"])
    assert Counter(r["used"] for r in data["Reviews"] if r["used"])==prices.days.uses
    verify_account_prices(c,prices)
    assert len(prices.days.cache)-stock==prices.days.uses["computed"]
    summary=dict(freeze=digest(HOME/"Freeze.json"),parent=parent,plan=PINS[PLAN],schedule=schedule,
                 opportunities=digest(r29["LOTS"]),control_source=digest(SOURCE/"Accounts.csv"),
                 controls=8,reused_controls=True,checked=len(prices.previous),prior_keys=stock,
                 old_inventory=prices.days.counts,coverage=coverage,archives_loaded=loaded,
                 pricing=prices.days.uses,reused_shared_origins=prices.origins_used,
                 new_keys=len(prices.days.new),usage_rows=len(prices.log),problems=issues,
                 sizes={name:len(rows) for name,rows in data.items()},gates=tests,
                 numerical_pass=all(all(check.values()) for check in tests.values()))
    return data,prices.days.new,prices.log,summary


def main():
    mode,*args=sys.argv[1:]
    r31,r29,r27=utilities()
    locked=r31["packed"](method())
    def save(name,raw):
        with (HOME/name).open("xb") as f:
            f.write(raw)
        assert (HOME/name).read_bytes()==raw
        return digest(HOME/name)
    if mode=="seal" and not args:
        print(save("Freeze.json",locked))
        return
    assert mode=="save" and len(args)==2
    assert locked==(HOME/"Freeze.json").read_bytes()
    for file in ("Accounts.csv","Sales.csv","Reviews.csv","New.csv","Usage.csv","Receipt.json"):
        assert not (HOME/file).exists()
    data,new,usage,receipt=run(r31,r29,r27,*args)
    table=r31["csv_bytes"]
    receipt["files"]={k+".csv":save(k+".csv",table(rows,r31["HEAD"] if k=="Sales" else None))
                      for k,rows in data.items()}
    fields=r31["IDENTITY"]+["cap","status"]+r31["LOT_FIELDS"]
    receipt["new_hash"]=save("New.csv",table(new,fields))
    keys=r31["IDENTITY"]+["cap","status","used","stock_prior","shared_prior","shared_origin","calculated","repeated"]
    receipt["usage_hash"]=save("Usage.csv",table(usage,keys))
    print(save("Receipt.json",r31["packed"](receipt)))
    print(receipt["sizes"],receipt["pricing"],receipt["new_keys"],receipt["problems"])


if __name__=="__main__":
    main()
