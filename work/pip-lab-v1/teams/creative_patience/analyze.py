"""PIP-178 paired controls, attribution and cross-section. All outcomes fixed."""
import csv
import json
import io
import sys
from collections import Counter, defaultdict
from itertools import combinations, product
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent
PRIOR = ROOT.parents[1] / "three_places"
NAMES = "ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP".split()
FIXED = "BNB+BTC+ETH"
BASKETS = ["+".join(b) for b in combinations(NAMES,3)]
SCENARIOS = list(product(("early","later"), ("standard","stress")))
MODES = ("Wait", "Once", "Hold")
CAPITAL = 8_000_000


def rows(filename, directory=ROOT):
    with (directory/filename).open(encoding="utf-8",newline="") as f:
        return list(csv.DictReader(f))


def table(records):
    s = io.StringIO(newline="")
    w = csv.DictWriter(s,list(records[0]),lineterminator="\n")
    w.writeheader()
    w.writerows(records)
    return s.getvalue().encode()


def index(records, keys):
    indexed = {tuple(row[k] for k in keys):row for row in records}
    assert len(indexed)==len(records)
    return indexed


def prior_check(accounts, daily, sales):
    result = {}
    for name, records, unit in (("Daily.csv",daily,"date"),("Sales.csv",sales,"sequence")):
        keys = ("window", "cost", unit)
        ours = index([r for r in records if r["mode"]=="Hold" and r["basket"]==FIXED], keys)
        theirs = index([r for r in rows(name,PRIOR) if r["mode"]=="Hold" and not r["excluded"]],keys)
        assert set(theirs) == set(ours)
        checked = 0
        for key,t in theirs.items():
            for field,value in t.items():
                if field!="excluded":
                    assert ours[key][field] == value,(key, field)
                    checked += 1
        result[name]=dict(rows=len(theirs),fields=checked)
    old = {(a["window"],a["cost"],a["mode"]):a for a in json.loads((PRIOR/"Accounts.json").read_bytes()) if not a["excluded"]}
    count = 0
    for w,c in SCENARIOS:
        a, t = accounts[w,c,"Hold",FIXED],old[w,c,"Hold"]
        for k in "net final gross fees rejected stops wins sales held_days lot_days peak worst_usd_micro drawdown_pct from_peak trough recovery".split():
            assert str(t[k] if t[k] is not None else "") == a["costs" if k=="fees" else k],(w,c,k,t[k],a)
            count+=1
    result["Accounts.json"]=dict(rows=4,fields=count)
    return old,result


def compile_results():
    read_accts, sales, daily, screen = (rows(file) for file in ["Accounts.csv","Sales.csv","Daily.csv","Screen.csv"])
    accts=index(read_accts,("window","cost","mode","basket"))
    assert len(accts)==2640 and len(BASKETS)==220
    original,matched=prior_check(accts,daily,sales)
    records = defaultdict(list)
    contribution = Counter()
    for r in sales:
        key = r["window"],r["cost"],r["mode"],r["basket"]
        records[key].append(r)
        contribution[key+(r["ticker"],)] += int(r["net"])
    denied = Counter((r["window"],r["cost"],r["mode"],r["basket"]) for r in rows("Denied.csv"))
    for key,account in accts.items():
        sold = records[key]
        assert len(sold) == int(account["sales"]) and int(account["rejected"]) == denied[key]
        assert int(account["missing"])==int(account["unpriced_exits"])==int(account["open_final"])==0
        assert sum(int(r["net"]) for r in sold)==int(account["net"])==int(account["final"])-CAPITAL
        assert sum(int(r["costs"]) for r in sold)==int(account["costs"])
        assert int(account["below_min_buys"]) == len(sold)
        assert sum(int(r["gross"])+int(r["stake"]) < (1000000 if r["ticker"]=="DOGE" else 5000000)
                   for r in sold)==int(account["below_min_sales"])
    assert all(int(a["final"])==CAPITAL and int(a["sales"])==0 for a in screen)
    annual, assets, omits, selections, tests, names = [], [], [], [], [], []
    all_checks = defaultdict(list)
    for w,c in SCENARIOS:
        keep,replace = (original[w,c,m]["final"] for m in ("Keep","Replace"))
        checks = {}
        for b in BASKETS:
            wait, once, hold = (accts[w,c,m,b] for m in MODES)
            target = int(wait["final"])
            assert target - int(once["final"]) == int(wait["repeat_net"])
            checks[b] = dict(cash=target>CAPITAL,hold=target>int(hold["final"]),once=target>int(once["final"]),
                             keep=target>keep,without_best=int(wait["without_best"])>0,hundred=int(wait["sales"])>=100)
            checks[b]["all_comparisons"] = all(checks[b][k] for k in ("cash","hold","once","keep"))
            checks[b]["all_economic"] = checks[b]["all_comparisons"] and checks[b]["without_best"]
            all_checks[b].append(checks[b])
            tests.append(dict(window=w,cost=c,basket=b,wait=target,once=int(once["final"]),hold=int(hold["final"]),
                              keep=keep,replace=replace,vs_hold=target-int(hold["final"]),
                              vs_once=target-int(once["final"]),vs_keep=target-keep,
                              vs_replace=target-replace,**{k+"_passed":int(v) for k,v in checks[b].items()}))
        for t in NAMES:
            group=[b for b in BASKETS if t in b.split("+")]
            assert len(group)==55
            differences=[contribution[w,c,"Wait",b,t]-contribution[w,c,"Hold",b,t] for b in group]
            names.append(dict(window=w,cost=c,ticker=t,baskets=len(group),min_delta=min(differences),
                              max_delta=max(differences),better=sum(d>0 for d in differences),
                              equal=differences.count(0),worse=sum(d<0 for d in differences)))
        for mode in MODES:
            primary = accts[w,c,mode,FIXED]
            mark = int(primary["final"])
            for n in ("all",2,1,0):
                group = [b for b in BASKETS if n=="all" or len(set(b.split("+")) & set(FIXED.split("+")))==n]
                assert len(group) == {"all":220,2:27,1:108,0:84}[n]
                cases = [accts[w,c,mode,b] for b in group]
                balances = [int(a["final"]) for a in cases]
                h = [total-int(accts[w,c,"Hold",b]["final"]) for b,total in zip(group,balances,strict=True)]
                o = [total-int(accts[w,c,"Once",b]["final"]) for b,total in zip(group,balances,strict=True)]
                selections.append(dict(window=w,cost=c,mode=mode,common_names=n,portfolios=len(cases),
                    fixed_final=mark,above_fixed=sum(v>mark for v in balances),equal_fixed=balances.count(mark),
                    below_fixed=sum(v<mark for v in balances),median_final=median(balances),
                    ahead_cash=sum(v>CAPITAL for v in balances),ahead_hold=sum(v>0 for v in h),tie_hold=h.count(0),
                    ahead_once=sum(v>0 for v in o),tie_once=o.count(0),ahead_keep=sum(v>keep for v in balances),
                    above_cash_without_best=sum(int(a["without_best"])>0 for a in cases),
                    min_sales=min(int(a["sales"]) for a in cases),max_sales=max(int(a["sales"]) for a in cases),
                    refused_accounts=sum(int(a["rejected"])>0 for a in cases),
                    refusals=sum(int(a["rejected"]) for a in cases)))
            prev = {"equity":CAPITAL,"settled":CAPITAL}
            history = [r for r in daily if (r["window"],r["cost"],r["mode"])==(w,c,mode)]
            held = records[w,c,mode,FIXED]
            for year in sorted({r["date"][:4] for r in history}):
                y = [r for r in history if r["date"].startswith(year)]
                booked = [s for s in held if s["exit"].startswith(year)]
                last = y[-1]
                change = int(last["settled"])-int(prev["settled"])
                assert change == sum(int(x["net"]) for x in booked)
                annual.append(dict(basket=FIXED, window=w,cost=c,mode=mode,year=year,realized=change,
                                   value=int(last["equity"])-int(prev["equity"]),held=int(last["positions"]),
                                   settled_end=int(last["settled"]),equity_end=int(last["equity"]),
                                   sales=len(booked),free_end=int(last["cash"]),closing_marks=int(last["equity"])-int(last["settled"])))
                prev=last
            assert int(prev["settled"])==int(prev["equity"])==mark
            exc=dict(window=w,cost=c,mode=mode)
            for t in FIXED.split("+"):
                closed = [s for s in held if s["ticker"]==t]
                total=sum(int(s["net"]) for s in closed)
                exc[t]=mark-CAPITAL-total
                assets.append(dict(window=w,cost=c,mode=mode,ticker=t,sales=len(closed),
                                   stops=sum(x["reason"]!="end" for x in closed),
                                   first_net=int(closed[0]["net"]),repeat_net=total-int(closed[0]["net"]),
                                   net=total,net_excluding=exc[t]))
            omits.append(exc)
    across = {label:sum(all(row[label] for row in series) for series in all_checks.values()) for label in all_checks[FIXED][0]}
    gates = []
    for row,s in zip(all_checks[FIXED],SCENARIOS,strict=True):
        w,c=s
        gates.append(dict(window=w,cost=c,**row,complete=True,executable=False,unseen=False,advance=False))
    result=dict(task="PIP-178",unit="microdollars, including half microdollars for even-sample medians",
                bars=31044,prior_hold_checks=matched,across_all_four=across,primary_checks=gates,
                cases=[item for item in selections if item["common_names"]=="all"],
                primary=[a for a in read_accts if a["basket"]==FIXED],
                modeled_sales_rows=len(sales),denial_rows=sum(denied.values()),screened_accounts=len(screen),
                basket_accounts=len(read_accts),admissible_buys_under_recorded_minimum=0)
    return {"Overview.json":(json.dumps(result,indent=2,sort_keys=True)+"\n").encode(),
            "Selection.csv":table(selections),"Paired.csv":table(tests),"Years.csv":table(annual),
            "Assets.csv":table(assets),"Omissions.csv":table(omits),"Contribution.csv":table(names)}


if __name__=="__main__":
    if not __debug__ or sys.version_info[:2]!=(3,12) or sys.argv[1] not in ("build","check"):
        raise ValueError("Use Python 3.12 -B and build or check")
    for name,content in compile_results().items():
        path=ROOT/name
        if sys.argv[1]=="build":
            with path.open("xb") as f:
                f.write(content)
        assert path.read_bytes()==content,name
    print("Prior Hold and all 220 paired combinations verified in each case")
