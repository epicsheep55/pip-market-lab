"""PIP-371. Use the sealed daily account and settle each feed and charge separately."""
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
getcontext().prec = 50
HOME = Path(__file__).resolve().parent
TEAM = HOME.parent
ROOT = HOME.parents[2]
R37 = ROOT/"ideas/round37/retest"
R39 = ROOT/"ideas/round39/retest"
PLAN = TEAM/"Plan.md"
CHOICES = TEAM/"breadth/Choices.csv"
GAPS = TEAM/"recovery/Gaps.csv"
EXTRA = TEAM/"recovery/Supplement.csv"
CAP = D(".62")
PINS = {
    CHOICES:"532ce124217bb929f2f353a2305d8df6fd166db7a78524e5f6e6f7449f090182",
    CHOICES.with_name("Receipt.json"):"ae08e45337ec6ad32189ade22a54f2a00e4340f0683c8ce6cc7101e795b39870",
    R39.parent/"Release.json":"e2b8ff4c5e097651a740486fb8cd4e8eaf33b7b4462f53b409b01c2c4f791834",
    R39.parent/"Terms.csv":"4648284f7ab70befcab5b44322283910b90c69ecc1e676f15100071392bf21fd",
    PLAN:"5c85e89e50a1d95083d6e8fc3e1e5d80c92645cfc5b0d53e322fbafe5364d0fd",
    R39/"Freeze.json":"ac4185f235596f5cd7f297ffea94238a030fa4ca9b9fb0f45e196c1a810db8d9",
    R39/"Receipt.json":"05a0e43a8ef3dbd31f0ec9d2675ff314a5753325a5857b59d0d134212dbe922e",
    R39/"Terms.csv":"4648284f7ab70befcab5b44322283910b90c69ecc1e676f15100071392bf21fd",
}


def digest(p):
    assert p==p.resolve() and p.is_relative_to(ROOT.parent)
    with p.open("rb") as f:
        return file_digest(f,"sha256").hexdigest()


def lock():
    pins = dict(PINS)
    assert digest(R39.parent/"Release.json")==pins[R39.parent/"Release.json"]
    source=json.loads((R39.parent/"Release.json").read_bytes())["files"]
    assert source["Terms.csv"]==source["retest/Terms.csv"]==pins[R39/"Terms.csv"]
    assert source["retest/Receipt.json"]==pins[R39/"Receipt.json"]
    assert digest(R39/"Freeze.json")==pins[R39/"Freeze.json"]
    for name, sha in json.loads((R39/"Freeze.json").read_bytes()).items():
        p=(ROOT/name).resolve()
        assert pins.setdefault(p,sha)==sha
    for path,sha in pins.items():
        assert digest(path)==sha, path.name
    for name in ("primary.py","test.py","Tests.log"):
        pins[HOME/name] = digest(HOME/name)
    return {p.relative_to(ROOT.parent).as_posix():sha for p,sha in pins.items()}


def opportunities(c, calendars):
    return {(f,m,c.v.iso(d),s) for f,seq in calendars.items() for d,s in seq.items()
            if s and d+25*c.H<c.U for m in c.TERMS}


def put(c, r39, days, lot, cap, status, rec, label):
    assert 0<cap<=CAP and lot[0] in c.SOURCES2 and lot[1] in c.TERMS
    assert c.v.epoch(lot[2])+25*c.H<c.U and lot[3] in days.rules
    if rec is not None:
        sys.modules["daycache"].validate(c,rec,lot,cap,days.rules[lot[3]])
    key=lot if cap==CAP else lot+(cap,)
    return r39["add"](days.cache,key,status,rec,label)


def prior_days(c, r31, r39, days):
    result = Counter()
    for label,file,total,unique in (("round37",R37/"New.csv",1031,1031),
                                    ("round39",R39/"Terms.csv",24920,17412)):
        receipt=c.data(file.with_name("Receipt.json"))
        assert not receipt["problems"]
        if label=="round39":
            assert receipt["files"]["Terms.csv"]==digest(file) and D(receipt["cap"])==CAP
            assert receipt["freeze"]==PINS[R39/"Freeze.json"] and receipt["size"]==total
        else:
            assert receipt["new_hash"]==digest(file) and receipt["new_keys"]==total
        seen=set()
        for r in r31["read"](file):
            lot=r39["key"](r)
            assert lot not in seen and D(r.get("cap",CAP))==CAP
            seen.add(lot)
            state=r["status"]
            rec=c.norm(r) if state=="ok" else None
            if rec is None:
                assert not any(r[field] for field in c.SOLD)
            added=put(c,r39,days,lot,CAP,state,rec,label)
            result[label if added else label+"_duplicate"]+=1
        assert len(seen)==total and result[label]==unique
    assert len(days.cache)==30078
    return result


def supplemental(c, r31, r39, days, wanted):
    result=Counter()
    before=set(days.cache)
    for label,path in (("main","Sales.csv"),("affordable","affordable/Sales.csv"),
                       ("support","support/Sales.csv")):
        for r in r31["read"](ROOT/path):
            if r.get("period")=="early":
                continue
            lot="kucoin",int(r["micro"]),r["decision"],r["symbol"]
            if lot not in wanted:
                continue
            cap=c.v.terms(D(r["settled"])-D(r["net"]))
            added=put(c,r39,days,lot,cap,"ok",c.norm(r),label)
            result[label if added else label+"_duplicate"]+=1
    for r in r31["read"](r39["QUANTITY"]):
        lot="kucoin",0,r["decision_utc"],r["symbol"]
        if lot not in wanted or not r["case"].endswith("/10/lot") or r["stage"] not in ("close","open"):
            continue
        added=put(c,r39,days,lot,D(r["cap"]),r["stage"],None,"quantity_hold")
        result["quantity_hold" if added else "quantity_hold_duplicate"]+=1
    expected={}
    for r in r31["read"](EXTRA):
        lot=r39["key"](r)
        assert lot in wanted and lot not in expected and D(r["cap"])==CAP
        expected[lot]=r["status"]
    assert expected=={k:days.cache[k][0] for k in days.cache.keys()-before}
    assert len(expected)==24 and result["main"]==18 and result["quantity_hold"]==6
    return result


def check_gaps(c, r31, r39, days, wanted):
    gaps=set()
    for r in r31["read"](GAPS):
        lot=r39["key"](r)
        assert D(r["cap"])==CAP and lot in wanted and lot not in gaps
        gaps.add(lot)
    assert wanted-days.cache.keys()==gaps, "reconcile before raw pricing"
    assert len(wanted)==3758 and len(gaps)==1096
    return gaps


def trace(prices, gaps, key):
    checked=set()
    for r in prices.days.new:
        assert D(0)<=r["cap"]<=CAP
        lot=key(r)
        if r["cap"]==CAP:
            assert lot in gaps
            checked.add(lot)
        else:
            lot=lot+(r["cap"],)
        assert lot not in prices.previous and lot not in prices.origins
    return dict(full_cap_priced=len(checked), full_cap_unused=len(gaps-checked),
                smaller_priced=sum(r["cap"]<CAP for r in prices.days.new))


def run(r37, r39, r31, r29, r27, parent, schedule, inventory, supplement):
    assert digest(TEAM/"Freeze.json")==parent and digest(CHOICES)==schedule
    assert digest(GAPS)==inventory and digest(EXTRA)==supplement
    certificate=json.loads(CHOICES.with_name("Receipt.json").read_bytes())
    assert not certificate["missing"] and not certificate["duplicates"] and certificate["files"]["Choices.csv"]==schedule
    c,rules=r37["load_prices"](r29)
    assert c.TIMES==r31["START"] and c.U==r31["END"] and c.H==r31["H"]
    assert c.TERMS==r31["FEES"] and tuple(c.SOURCES2)==r31["FEEDS"]
    assert c.TICKET==CAP and c.v.FLOOR==D(".42") and c.v.STOP==D(".85")
    calendars=r37["schedules"](r31,r31["read"](CHOICES))
    controls=r31["controls"]()
    prices,coverage=r37["prior"](c,r29,r27,rules)
    wanted=opportunities(c,calendars)
    layers=prior_days(c,r31,r39,prices.days)
    extra=supplemental(c,r31,r39,prices.days,wanted)
    gaps=check_gaps(c,r31,r39,prices.days,wanted)
    prices.previous=frozenset(prices.days.cache)
    stock=len(prices.previous)
    data={"Accounts":[], "Sales":[], "Reviews":[]}
    tests,issues,loaded={},[],[]
    for feed in r31["FEEDS"]:
        market=r37["LazyBook"](feed,lambda name:r37["local_prices"](c,rules,name))
        for window,micro in product(c.TIMES,c.TERMS):
            key=window,feed,micro
            row,sold,reviews,problem=r37["account"](c,r27,key,calendars[feed],controls[key],prices,market)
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
    r37["verify_account_prices"](c,prices)
    assert len(prices.days.cache)-stock==prices.days.uses["computed"]
    checked=trace(prices,gaps,r39["key"])
    summary=dict(freeze=digest(HOME/"Freeze.json"),parent=parent,plan=PINS[PLAN],schedule=schedule,
                 opportunities=digest(r29["LOTS"]),control_source=digest(ROOT/"source/Accounts.csv"),
                 controls=8,reused_controls=True,checked=stock,prior_keys=stock,
                 terms=PINS[R39/"Terms.csv"], extra=extra,layers=layers,inventory=inventory,supplement=digest(EXTRA),
                 possible=len(wanted),full_cap_gaps=len(gaps),gap_usage=checked,
                 old_inventory=prices.days.counts,coverage=coverage,archives_loaded=loaded,
                 pricing=prices.days.uses,reused_shared_origins=prices.origins_used,
                 new_keys=len(prices.days.new),usage_rows=len(prices.log),problems=issues,
                 sizes={name:len(rows) for name,rows in data.items()},gates=tests,
                 numerical_pass=all(all(check.values()) for check in tests.values()))
    return data,prices.days.new,prices.log,summary


def save(name,raw):
    with (HOME/name).open("xb") as f:
        f.write(raw)
    assert (HOME/name).read_bytes()==raw
    return digest(HOME/name)


def main():
    mode,*args=sys.argv[1:]
    pins=lock()
    r37=runpy.run_path(str(R37/"primary.py"))
    r39=runpy.run_path(str(R39/"primary.py"))
    r31,r29,r27=r37["utilities"]()
    locked=r31["packed"](pins)
    if mode=="seal" and not args:
        print(save("Freeze.json",locked))
        return
    assert mode=="save" and len(args)==4
    assert locked==(HOME/"Freeze.json").read_bytes()
    for file in ("Accounts.csv","Sales.csv","Reviews.csv","New.csv","Usage.csv","Receipt.json"):
        assert not (HOME/file).exists()
    data,new,usage,receipt=run(r37,r39,r31,r29,r27,*args)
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
