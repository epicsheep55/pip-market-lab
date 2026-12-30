"""PIP-419. Filtered nominations, unchanged daily account and verified prior terms."""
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
R41 = ROOT/"ideas/round41/retest"
R47 = ROOT/"ideas/round47/retest"
R49 = ROOT/"ideas/round49/retest"
R55 = ROOT/"ideas/round55/retest"
R15 = "ideas/round15/Results.csv"
PINS = {
    PLAN:"f1b1d1b0a0bf31f74887114e7807ca9e5044bdbd1d9ae9033a337da798464139",
    R55/"primary.py":"42541143274e595fb8fd7a3f76520972af98703125280cb8708339b1c8f0815c",
    R55/"Freeze.json":"77f4bf267cf8a940ac4b4e3d0c2d32d3fd60822275832c1f2bc5d8578c9ea272",
    R49/"primary.py":"3b7a557f1f54e8b7fa183bb639bb0af13c78a02d9f3212eb636cd8d4707d1a04",
    R49/"Freeze.json":"6651e0640a0413e5ca036b4ab156b81a775e39e54480751c1c5f5ea7c8dc05f2",
    R47/"primary.py":"b43ad22a5bae8fafa2d013c0ade7f9272efb26346e0d85013c078770369b5417",
    R47/"Freeze.json":"f678e3e98f254e003607547f7b3039e9e604791f97d8017c5340480b09c211ea",
    R41/"primary.py":"13a4bf33b6cc935dabae84fa5aa75183f26b2c5115b1c3802fc9dc4a42fe2b73",
    R41/"Freeze.json":"c7183fe3743ce6b9c355b5e4c9f7f95ac703e1e215b978b8213f4c2a16a9fc1f",
    R37/"primary.py":"d71c1b90001bd5939d6bcb0c19fb2bce2789ffda0d3a1aa4a853de9288b6009e",
    R37/"pricing.py":"bda278e4b4e3e706a0b3fcb8e1f06253cb3cffd8ddfb8f2a8812020567ba1def",
    R39/"primary.py":"dcf4ce5a611042255917ba28bdc776edf7f9901b394882f145ed977702988112",
}
DEFERRED = {
    R55/"New.csv":"f064f8b6aaf5ffa0581864d66318feaea0fc738ad6235fb8131c0b9cb110c039",
    R55/"Receipt.json":"02acb98c113cf43ad30e80121432ca9b949c3baeb70774e9fd20fcea4fb0e505",
    R49/"New.csv":"ead6e2e6c6be7038dc940f225fc05c50e09c700b9a73852b8ebf9f0fecf7efda",
    R49/"Receipt.json":"901b7c8776d4ec7f78279060e7f7675fa59662db4d6f3a4171d2bda3ec923efb",
    R47/"New.csv":"cdaada94b95f179599678b6ecd490b48960dadffab53e7247b4a1b9010cf18b9",
    R47/"Receipt.json":"4e9c890c25fef75174da1b12fe292eec5d07c3291f9714e1b0282bb392b8bb07",
    R41/"New.csv":"03ef3b41b9aab8bf53568abfc96bc079af85bca9ab1d919d415d0fd699665c0e",
    R41/"Receipt.json":"3ff5dd04354cb09c3f3c86965f63087cb380e65577e887e25a6f9f7817ca49dc",
    ROOT/R15:"dca7786c47993693f57ad4f5b24cb7649fa26910fa89e375277901adbf102961",
}


def digest(p):
    assert p==p.resolve() and p.is_relative_to(ROOT.parent)
    with p.open("rb") as f:
        return file_digest(f,"sha256").hexdigest()


def lock():
    # Preflight verifies only the plan, implementation and method manifest.
    pins = dict(PINS)
    for path,sha in pins.items():
        assert digest(path)==sha, path.name
    for name in ("primary.py","test.py","Tests.log"):
        pins[HOME/name] = digest(HOME/name)
    return {p.relative_to(ROOT.parent).as_posix():sha for p,sha in (pins|DEFERRED).items()}


assert digest(R41/"primary.py")==PINS[R41/"primary.py"]
r41=runpy.run_path(str(R41/"primary.py"))
put,opportunities,trace=(r41[name] for name in ("put","opportunities","trace"))


def add_checked(c, r39, days, rows, label):
    """A new archive must be disjoint. Revalidate each sale and every refusal."""
    assert label in ("round41","round47","round49","round55")
    count=0
    for r in rows:
        lot=r39["key"](r)
        state=r["status"]
        assert D(r["cap"])==CAP and lot not in days.cache
        assert state in ("ok","close","open")
        rec=c.norm(r) if state=="ok" else None
        if rec is None:
            assert not any(r[field] for field in c.SOLD)
        else:
            assert c.v.epoch(r["entry"])==c.v.epoch(lot[2])+c.H
            assert c.v.epoch(r["exit"])<=c.v.epoch(lot[2])+25*c.H
        assert put(c,r39,days,lot,CAP,state,rec,label)
        count+=1
    return count


def known(c, r31, r39, days):
    result=r41["prior_days"](c,r31,r39,days)
    for path,label,expected in ((R41,"round41",894),(R47,"round47",344),(R49,"round49",18),
                                (R55,"round55",226)):
        for p in (path/"Receipt.json",path/"New.csv"):
            assert digest(p)==DEFERRED[p]
        cert=c.data(path/"Receipt.json")
        assert not cert["problems"] and cert["freeze"]==PINS[path/"Freeze.json"]
        assert cert["new_hash"]==DEFERRED[path/"New.csv"] and cert["new_keys"]==expected
        if path in (R47,R49,R55):
            assert cert["prior41"]==DEFERRED[R41/"New.csv"]
        if path in (R49,R55):
            assert cert["prior47"]==DEFERRED[R47/"New.csv"]
        if path==R55:
            assert cert["prior49"]==DEFERRED[R49/"New.csv"]
        result[label]=add_checked(c,r39,days,r31["read"](path/"New.csv"),label)
        assert result[label]==expected
    assert len(days.cache)==31560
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
    early={}
    for r in r31["read"](EXTRA):
        lot=r39["key"](r)
        assert lot in wanted and lot not in expected and D(r["cap"])==CAP
        expected[lot]=r["status"]
        if r["source"]==R15:
            assert r["status"]=="close" and lot[0]=="kucoin"
            early[lot]=int(r["line"])
    if early:
        assert digest(ROOT/R15)==DEFERRED[ROOT/R15]
        for line,r in enumerate(r31["read"](ROOT/R15),2):
            lot="kucoin",int(r["micro"]),r["decision"],r["symbol"]
            if early.get(lot)!=line:
                continue
            assert r["period"] in ("later","recent") and r["mode"]=="stop"
            assert r["prior_ok"]=="0" and r["status"]=="unavailable"
            assert put(c,r39,days,lot,CAP,"close",None,"round15")
            result["round15"]+=1
        assert result["round15"]==len(early)
    assert expected=={k:days.cache[k][0] for k in days.cache.keys()-before}
    return result


def check_gaps(records, key, cache, wanted):
    gaps=set()
    for r in records:
        lot=key(r)
        assert D(r["cap"])==CAP and lot in wanted and lot not in gaps
        gaps.add(lot)
    assert wanted-cache.keys()==gaps, "reconcile before raw pricing"
    return gaps


def run(r37, r39, r31, r29, r27, parent, schedule, receipt_pin, inventory, supplement):
    assert digest(TEAM/"Freeze.json")==parent and digest(CHOICES)==schedule
    assert digest(GAPS)==inventory and digest(EXTRA)==supplement
    assert digest(CHOICES.with_name("Receipt.json"))==receipt_pin
    assert r31["packed"](r41["lock"]())==(R41/"Freeze.json").read_bytes()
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
    layers=known(c,r31,r39,prices.days)
    extra=supplemental(c,r31,r39,prices.days,wanted)
    gaps=check_gaps(r31["read"](GAPS),r39["key"],prices.days.cache,wanted)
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
                 terms=r41["PINS"][R39/"Terms.csv"],prior41=DEFERRED[R41/"New.csv"],
                 prior47=DEFERRED[R47/"New.csv"],prior49=DEFERRED[R49/"New.csv"],
                 prior55=DEFERRED[R55/"New.csv"],choice_receipt=receipt_pin,
                 extra=extra,layers=layers,inventory=inventory,supplement=digest(EXTRA),
                 possible=len(wanted),full_cap_gaps=len(gaps),gap_usage=checked,
                 old_inventory=prices.days.counts,coverage=coverage,archives_loaded=loaded,
                 pricing=prices.days.uses,reused_shared_origins=prices.origins_used,
                 pricing_by_window={w:Counter(r["used"] for r in prices.log if r["window"]==w) for w in c.TIMES},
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
    assert mode=="save" and len(args)==5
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
