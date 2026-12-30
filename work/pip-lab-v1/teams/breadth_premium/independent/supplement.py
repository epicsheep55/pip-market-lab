"""Additional reconciliation for the original and time-resolution supplement.

The original independent tables are immutable. Derive the extra display columns
from those tables, archive and schedule, then check against the lead's CSVs.
"""
from __future__ import annotations
from collections import defaultdict, Counter
import csv
from datetime import date
from fractions import Fraction
import io
import json
from pathlib import Path
from statistics import median
import sys

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from archive import DAY, Book, D, digest, ensure
from replay import PERIODS, credits, days, bake, write_new, USD
from cadence.trial import read


def rows(path):
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8-sig"))))


def group(row):
    return tuple(row[x] for x in ("period","bps","mode","arm"))


def add_account_fields(tape, account, trades, by_case, notes):
    p,rate,mode,arm = group(account)
    exposure = Counter()
    change = Counter()
    marks = set()
    details = set()
    for t in trades:
        token = t["symbol"]
        a, b = date.fromisoformat(t["entry"]), date.fromisoformat(t["exit"])
        op = tape.openings[token, a]
        for day in days(a,b):
            exposure[day] += int(t["debit"])
            value = tape.closings.get((token,day))
            if value is None:
                marks.add(day)
                details.add((token,str(day),str(a),str(b)))
            elif day < b:
                change[day] += credits(int(t["principal"]),op,value,int(rate))[1]-int(t["debit"])
    closed = Counter()
    for t in trades:
        closed[date.fromisoformat(t["exit"])] += int(t["net"])
    value = high = int(account["start"])
    record = PERIODS[p][0]
    decline = Fraction(0)
    dollar = 0
    began = ended = ""
    for dt in days(*PERIODS[p]):
        value += closed[dt]
        if dt in marks:
            continue
        total = value + change[dt]
        if total > high:
            high = total
            record = dt
        if Fraction(high - total, high) > decline:
            dollar = high-total
            decline = Fraction(dollar,high)
            began, ended = str(record),str(dt)
    ensure(int(account["cash"])+int(account["paid"])==value, "checkpoint cash")
    ensure(str(int(decline*USD) if not marks else "")==account["dd_ppm"], "drawdown")
    omit = ""
    if mode=="skip":
        best = min(by_case[p,rate,"compound",arm], key=lambda t:(-int(t["net"]),t["entry"],t["symbol"]))
        omit = best["entry"]+" "+best["symbol"]
    if mode=="exclude":
        earnings = Counter()
        for t in by_case[p,rate,"compound","wide"]:
            earnings[t["symbol"]] += int(t["net"])
        omit = min(earnings,key=lambda k:(-earnings[k],k))
    ensure(notes["lost_marks"]==len(marks) and not notes["gaps"] and not notes["open_at_stop"],
           "missing outcome")
    charges = [int(t["debit"]) for t in trades]
    account.update(gross=sum(int(t["gross"])-int(t["principal"]) for t in trades),
                   dd_loss=dollar if not marks else "",dd_start=began if not marks else "",
                   dd_end=ended if not marks else "",entry_weeks=len({t["entry"] for t in trades}),
                   unique=len({t["symbol"] for t in trades}),days_exposed=len(exposure),
                   debit_days=sum(exposure.values()),missing_marks=len(marks),block="",
                   open_at_stop=0,known_closed=sum(closed.values()),omit=omit,
                   min_ticket=min(charges,default=""),max_ticket=max(charges,default=""))
    return details


def rebuild(root,tape):
    data = {name:rows(root / (name+".csv")) for name in ("Accounts","Monthly","Trades")}
    diagnostics = {tuple(str(x[k]) for k in ("period","bps","mode","arm")):x
                   for x in json.loads((root/"Diagnostics.json").read_bytes())}
    by_case = defaultdict(list)
    for t in data["Trades"]:
        by_case[group(t)].append(t)
    gaps = Counter()
    for row in data["Accounts"]:
        key = group(row)
        gaps.update(add_account_fields(tape,row,by_case[key],by_case,diagnostics[key]))
    decisions, issues = [], []
    for row in rows(root/"Signals.csv"):
        ref = date.fromisoformat(row["entry"])
        covered, lacking = {}, []
        for symbol,series in sorted(tape.days.items()):
            if any(ref-i*DAY not in series for i in range(2,31)):
                lacking.append(symbol)
            else:
                covered[symbol] = median(series[ref-i*DAY].turnover for i in range(2,30))
        roster = row["roster"].split()
        ordered = sorted(roster,key=lambda name:(-covered[name],name))
        small = sorted(set(covered)-set(roster))
        ensure(all(tape.days[n][ref-2*DAY].turnover < USD for n in small),"unclassified")
        ensure(all(tape.days[n][ref-2*DAY].turnover >= USD for n in roster),"threshold")
        decisions.append(dict(period=row["period"],entry=row["entry"],available=len(roster),
                              eligible=" ".join(ordered),six=row["busy"],narrow=row["narrow"],wide=row["wide"],
                              no_history=" ".join(lacking),small=" ".join(small)))
        for arm in ("narrow","wide"):
            for name in row[arm].split():
                for rate in ("20","50"):
                    ensure((name,ref) in tape.openings and 620000*10000//(10000+int(rate)) < USD,"pilot")
                    issues.append(dict(period=row["period"],bps=rate,mode="pilot",arm=arm,day=row["entry"],
                                       symbol=name,action="buy",reason="minimum"))
    pairs, diffs = [], []
    for item in json.loads((root / "Checks.json").read_bytes()):
        p,rate = item["period"],str(item["bps"])
        block = []
        for s in decisions:
            day = s["entry"]
            if s["period"] != p:
                continue
            names = {side:set(s[side].split()) for side in ("narrow","wide")}
            values = {}
            for side in names:
                picks = [t for t in by_case[p,rate,"fixed",side] if t["entry"]==day]
                ensure({t["symbol"] for t in picks}==names[side],"equal funding")
                values[side] = sum(int(t["net"]) for t in picks)
            n,w = names["narrow"],names["wide"]
            block.append(dict(period=p,bps=rate,entry=day,count=len(n),matched=True,shared=len(n&w),
                              swapped=len(w-n),removed=" ".join(sorted(n-w)),added=" ".join(sorted(w-n)),
                              delta=values["wide"]-values["narrow"],**values))
        pairs.extend(block)
        diffs.append(dict(period=p,bps=rate,weeks=item["weeks"],matched=len(block),
                          changed=item["changed_weeks"],wins=item["higher"],losses=item["lower"],
                          swaps=item["switched"],shared=item["common"],net_delta=item["net_difference"],
                          best_week=item["strongest"][0],best_delta=item["strongest"][1],
                          without_best=item["excluding_week"],worst_delta=min(r["delta"] for r in block if r["swapped"]),
                          matched_subtotal=sum(r["delta"] for r in block)))
    data.update(Decisions=decisions,Issues=issues,Pairs=pairs,Differences=diffs)
    return data,dict((" ".join(k),v) for k,v in gaps.items())


def compare_folder(root,lead,tape):
    local = json.loads((root / "Receipt.json").read_bytes())
    for f,sha in local.get("evidence",local)["files"].items():
        ensure(sha==digest((root/f).read_bytes()),f)
    source = json.loads((lead/"Receipt.json").read_bytes())
    payload, gaps = rebuild(root,tape)
    evidence = {}
    for name,expect in payload.items():
        path = lead/(name+".csv")
        ensure(digest(path.read_bytes()) == source["files"][path.name], "lead pin")
        observed = rows(path)
        fields = sorted(observed[0])
        def normalize(dataset):
            ensure(all(sorted(x)==fields for x in dataset), "columns "+name)
            return Counter(tuple(str(row[k]) for k in fields) for row in dataset)
        left,right=normalize(observed),normalize(expect)
        if left!=right:
            print(name, list((left-right).elements())[:1], list((right-left).elements())[:1])
            raise ValueError("disagreement "+name)
        evidence[name] = dict(rows=len(observed),cells=len(observed)*len(fields),sha256=digest(path.read_bytes()))
    return dict(agreement=True,records=evidence,mark_gaps=gaps,
                fields=sum(x["cells"] for x in evidence.values()),
                rows=sum(x["rows"] for x in evidence.values()),
                lead_receipt=digest((lead/"Receipt.json").read_bytes()),
                peer_receipt=digest((root/"Receipt.json").read_bytes()),
                source=digest(Path(__file__).read_bytes()))


def main():
    action, = sys.argv[1:]
    ensure(action in ("run","check"),"mode")
    for root,lead,tape in [(BASE,BASE.parent,Book().read()),(BASE/"cadence",BASE.parent/"cadence",read())]:
        report=compare_folder(root,lead,tape)
        record=root/"Supplement.json"
        if action=="run":
            write_new(record,bake(report))
        ensure(record.read_bytes()==bake(report),"changed check")
        print(root.name,report["rows"],report["fields"],report["mark_gaps"])


if __name__ == "__main__":
    main()
