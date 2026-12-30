"""Predeclared PIP-215 accounts. Requires the method and operator source-map digests."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from collections import Counter, defaultdict
from dataclasses import asdict
import json
from record import (HERE, LAB, TICKERS, read, encode, hash_of, check, output, require_version,
                    save, table, verify_seal)
from replay import (START, ZERO, H, EPS, ARCHIVE, WINDOWS, iso, month, parse, rank, history,
                    run, challenge, read_rules)

ACTIVE = ("lot","frac")
ADVERSE = (0,10,40)
FIELDS = ("cash","net","closed_net","wins","stops","settled_dd","marked_dd","missing_marks",
          "reviews","signals","missed_history","busy","late","rejected_close","rejected_open",
          "missed_entry","unresolved","peak","best_d","no_best","best_asset","transfer_room")
COST = ("debit","credit","principal","gross","fees","adverse_and_ticks","unused_cap")


def read_inputs(pin):
    src_blob = read(HERE/"Source.json")
    check(hash_of(src_blob) == pin, "Source map digest changed")
    source = json.loads(src_blob)
    check(set(source["sha256"]) == set(TICKERS), "Expected seven source digests")
    bars, audit = {},{}
    for sym in TICKERS:
        blob = read(LAB/"venue_public"/(sym+".csv"))
        check(hash_of(blob) == source["sha256"][sym], "Operator pin " + sym)
        bars[sym],audit[sym] = parse(blob)
    return bars,audit


def ledgers(key, result, effects, left, right):
    trades = result["sales"]
    pending = result["pending"]
    monthly = {m:dict(n=0,wins=0,spend=ZERO,credit=ZERO,profit=ZERO,fees=ZERO)
               for m in sorted({month(t) for t in range(left,right,24*H)})}
    rows,asset_rows = [], []
    by_name = defaultdict(list)
    free = START
    for t,extra in zip(trades,effects,strict=True):
        d,s,e,x,why,units,buy,sell,debit,credit,net,settled = t
        check(abs(free-debit+credit-settled) < EPS and
              abs(net-credit+debit) < EPS and left <= d < e <= x < right, "Ledger")
        free = settled
        monthly[month(e)]["spend"] += debit
        m = monthly[month(x)]
        m["n"] += 1
        m["wins"] += int(net > 0)
        m["credit"] += credit
        m["profit"] += net
        m["fees"] += extra[5]
        by_name[s].append(t)
        rows.append([key,iso(d),s,iso(e),iso(x),*t[4:],*extra])
    if pending and pending.get("entry") is not None:
        monthly[month(pending["entry"])]["spend"] += pending["debit"]
    by_month = []
    total, settled_total = START,START
    for m,v in monthly.items():
        if result["unresolved"] is not None and m > month(result["unresolved"]):
            break
        total += v["credit"]-v["spend"]
        settled_total += v["profit"]
        unsettled = settled_total-total
        check(unsettled >= -EPS and unsettled <= START/10+EPS, "Unsettled principal")
        by_month.append([key,m,v["n"],v["wins"],v["spend"],v["credit"],v["profit"],
                         v["fees"],total,settled_total,ZERO if abs(unsettled) < EPS else unsettled,
                         int(result["unresolved"] is not None and m == month(result["unresolved"]))])
    recovered = free if pending is None else free-pending["debit"]
    check(abs(total-recovered) < EPS and abs(settled_total-free) < EPS, "Monthly reconciliation")
    for s in TICKERS:
        ls = by_name[s]
        failures = sum(n for stage,source,why,n in result["refusals"] if source == s)
        asset_rows.append([key,s,failures,len(ls),sum(t[10]>0 for t in ls),
                           sum((t[8] for t in ls),ZERO),sum((t[9] for t in ls),ZERO),
                           sum((t[10] for t in ls),ZERO)])
    return rows,by_month,asset_rows


def integrity(r, sol, full_coverage):
    exclusions = r.get("rerank")
    return dict(complete_data=full_coverage,
                complete_prices=r["cash"] is not None and not r["missing_marks"] and
                    not r["missed_entry"] and not r["missed_history"],
                at_least_100=len(r["sales"]) >= 100,
                positive=r["net"] is not None and r["net"] > 0,
                beats_sol=r["cash"] is not None and sol["cash"] is not None and
                    r["cash"] > sol["cash"],
                positive_omitting_best=r.get("best_d") is None or
                    (r.get("no_best") is not None and r["no_best"] > START),
                positive_excluding_best_name=exclusions is None or
                    (exclusions["cash"] is not None and exclusions["cash"] > START))


def calculate(book, audit):
    rules = read_rules()
    grid = range(*WINDOWS["all"],6*H)
    scans = {d:history(book,d) for d in grid}
    signals = {s:{d:rank(row,s) for d,row in scans.items()} for s in (None,*TICKERS)}
    universe = signals[None]
    all_accounts, gate = {},{}
    summary,sales,monthly,reviews,assets = [],[],[],[],[]
    coverage = dict(archive=ARCHIVE, hours_per_series=(ARCHIVE[1]-ARCHIVE[0])//H,
                    series=audit, valid_hours=sum(v["valid"] for v in audit.values()),
                    reviews=len(grid), withheld=sum(v[1]=="missing" for v in universe.values()),
                    nominations=sum(v[0] is not None for v in universe.values()),windows={})
    for name,(left,right) in WINDOWS.items():
        included = range(left,right,6*H)
        cov = dict(start=left, end_exclusive=right, reviews=len(included),
                   withheld=sum(universe[d][1]=="missing" for d in included),
                   nominations=sum(universe[d][0] is not None for d in included),
                   unavailable_bars_including_warmup=sum(
                      t not in book[s] for s in TICKERS for t in range(left-168*H,right,H)),
                   turnover_warnings=sum(left-168*H <= t < right for meta in audit.values()
                                         for t in meta["turnover_price_warnings"]))
        cov["max_unstopped_sales"] = len(range(left,right-25*H,30*H))
        coverage["windows"][name] = cov
        for bp in ADVERSE:
            group = {}
            for kind in (*ACTIVE,"sol"):
                key = f"{name}/{bp}/{kind}"
                r,log,effects = run(book,universe,rules,left,right,bp,kind,events=True)
                if kind in ACTIVE:
                    challenge(r,book,signals,rules,left,right,bp,kind)
                nonshared, last = 0, -1
                for trade in r["sales"]:
                    if trade[0]-168*H > last:
                        nonshared += 1
                        last = trade[3]
                r["disjoint_histories_through_sale"] = nonshared
                group[kind] = all_accounts[key] = r
                review_rows,monthly_rows,asset_rows = ledgers(key,r,effects,left,right)
                sales.extend(review_rows)
                monthly.extend(monthly_rows)
                assets.extend(asset_rows)
                reviews.extend([key,iso(t),*data] for t,*data in log)
                excluded = r.get("rerank")
                summary.append([name,bp,kind,len(r["sales"]),*[r.get(k) for k in FIELDS],
                                excluded["cash"] if excluded else None,
                                len(excluded["sales"]) if excluded else None,
                                *[r["money"][k] for k in COST],nonshared])
            gate[f"{name}/{bp}"] = integrity(group["lot"],group["sol"],
                cov["unavailable_bars_including_warmup"] == 0 and cov["turnover_warnings"] == 0)
    coverage.update(rows=len(sales), account_count=len(all_accounts),
                    distinct_entries=len({(t[1],t[2]) for r in all_accounts.values() for t in r["sales"]}),
                    distinct_round_trips=len({(t[1],t[2],t[3])
                                        for r in all_accounts.values() for t in r["sales"]}))
    check(len(all_accounts) == 54 and len(reviews) == sum(r["reviews"] for r in all_accounts.values()),
          "Expected all review rows")
    guide = dict(cases=gate,
                 uninterrupted_checks=all(all(gate[f"{name}/{bp}"].values())
                                for name in ("prior","all") for bp in (10,40)),
                 every_shorter_period_positive=all(gate[f"{name}/{bp}"]["positive"]
                                for name in ("first","second","third","december") for bp in (10,40)))
    return {
        "Accounts.json":encode(all_accounts),
        "Coverage.json":encode(coverage),
        "Checks.json":encode(guide),
        "Rules.json":encode({s:asdict(v) for s,v in rules.items()}),
        "Signals.csv":table(["decision_utc","symbol","regime","rising"],
                            ([iso(t),*val] for t,val in universe.items())),
        "Accounts.csv":table(["window","adverse_bp","kind","sales",*FIELDS,"exclusion_cash",
                             "exclusion_sales",*COST,"disjoint_histories_through_sale"],summary),
        "Reviews.csv":table("case decision_utc symbol regime disposition stage cap price units principal".split(),
                            reviews),
        "Sales.csv":table(("case decision_utc symbol entry_utc exit_utc reason units buy sale debit credit "
                  "net settled raw_open raw_exit cap principal unused_cap fees adverse_and_ticks gross "
                  "stress_sale_price").split(),sales),
        "Monthly.csv":table(("case month sales wins debits credits closed_net closed_fees cash_remaining "
                         "start_plus_closed_net unsettled_debit frozen").split(),monthly),
        "Assets.csv":table("case symbol sizing_refusals sales wins debit credit closed_net".split(),assets)
    }


def synthetic():
    from replay import Bar,D
    first,end = ARCHIVE
    book = {}
    for s in TICKERS:
        hist = {}
        for i,t in enumerate(range(first,end,H)):
            v = D(10) + D(i%300)/200
            hist[t] = Bar(v,v,v,v)
        book[s] = hist
    audit = {s:dict(rows=len(b),valid=len(b),missing=[],invalid={},turnover_price_warnings=[])
             for s,b in book.items()}
    baseline = calculate(book,audit)
    results = json.loads(baseline["Accounts.json"])
    check(len(results["all/10/lot"]["sales"]) > 100, "Expected synthetic decisions")
    checks = json.loads(baseline["Checks.json"])
    check(checks["cases"]["all/10"]["complete_data"], "Synthetic completeness")
    del book["BNB"][WINDOWS["all"][0]+3*H]
    audit["BNB"]["missing"].append(WINDOWS["all"][0]+3*H)
    audit["BNB"]["rows"] -= 1
    audit["BNB"]["valid"] -= 1
    damaged = calculate(book,audit)
    errors = json.loads(damaged["Accounts.json"])
    check(errors["all/10/lot"]["cash"] is None and
          errors["all/10/lot"]["unresolved"] == WINDOWS["all"][0]+3*H, "Synthetic freeze")
    check(not json.loads(damaged["Checks.json"])["cases"]["all/10"]["complete_data"],
          "Synthetic gap coverage")
    print("Synthetic full archive and missing held hour verified across 54 accounts each")


if __name__ == "__main__":
    require_version()
    if sys.argv[1:] == ["synthetic"]:
        synthetic()
    else:
        action,seal,source = sys.argv[1:]
        check(action in ("issue","repeat"), "Use issue or repeat")
        verify_seal(seal)
        book,audit = read_inputs(source)
        files = calculate(book,audit)
        hashes = {k:output(k,v,action=="issue") for k,v in files.items()}
        receipt = dict(seal=seal,source=source,outputs=hashes)
        if action == "issue":
            save("Receipt.json",receipt)
        else:
            old = json.loads(read(HERE/"Receipt.json"))
            check(all(old[k] == v for k,v in receipt.items()), "Receipt mismatch")
            print("Verified",len(hashes),"artifacts",hash_of(read(HERE/"Receipt.json")))
