"""Frozen, settled-event attribution only. No account replay or external data."""
import csv
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
ARCHIVE=HERE.parents[3]/"progress50/ideas/round59"
AGREEMENT="8476698d630c2a72163514546deddd62ee9d14f9286b0b68b1d74c46b17b59eb"
SCOPE="8832c87ba777adb6d88c5e6d7f33468ca19e755dde6abd29f5384e0479ec708f"
UNIT=10**12
BASE=8*UNIT
GOAL=3*UNIT
WIDTH=72


def hour(text):
    t=datetime.fromisoformat(text)
    assert text.endswith(":00Z") and t.minute==t.second==t.microsecond==0
    return int(t.timestamp())//3600


def iso(h):
    return datetime.fromtimestamp(h*3600,timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


START={"full":hour("2025-08-01T00:00Z"),"restart":hour("2026-08-01T00:00Z")}
END=hour("2026-12-01T00:00Z")


def cash(s):
    v=Decimal(s)*UNIT
    assert v.is_finite() and int(v)==v
    return int(v)


def usd(x):
    return ("-" if x<0 else "")+f"{abs(x)//UNIT}.{abs(x)%UNIT:012d}"


def read():
    assert hashlib.sha256((HERE/"Scope.md").read_bytes()).hexdigest()==SCOPE
    assert hashlib.sha256((ARCHIVE/"Agreement.json").read_bytes()).hexdigest()==AGREEMENT
    proof=json.loads((ARCHIVE/"Agreement.json").read_bytes())
    assert proof["study"]=="PIP-426" and proof["missing"]==proof["unresolved"]==0
    assert proof["hold_hours"]==72 and proof["entry_delay_hours"]==1
    tables=[]
    for title in ("Accounts","Sales"):
        file=ARCHIVE/(title+".csv")
        assert hashlib.sha256(file.read_bytes()).hexdigest()==proof["files"][file.name]
        with file.open(encoding="utf-8-sig",newline="") as f:
            rows=list(csv.DictReader(f))
        assert len(rows)==proof["verified"][title]
        tables.append(rows)
    return tables


@dataclass(frozen=True)
class Sale:
    entry:int
    exit:int
    amount:int
    ticker:str
    reason:str


def key(t):
    return t["window"],t["feed"],t["micro"]


def ledgers():
    accounts,trades=read()
    grouped=defaultdict(list)
    for t in trades:
        grouped[key(t)].append(t)
    required={(w,f,m) for w in START for f in ("kucoin","binance") for m in ("0","200")}
    assert set(grouped)==set(map(key,accounts))==required and len(accounts)==8 and len(trades)==420
    records={}
    for account in accounts:
        k=key(account)
        start=START[k[0]]
        assert not account["problem"] and int(account["missing"])==int(account["unresolved"])==0
        assert cash(account["outstanding_debit"])==0
        balance=peak=BASE
        peak_at=start
        lots=[]
        for t in grouped[k]:
            entry,exit=hour(t["entry"]),hour(t["exit"])
            assert start<=hour(t["decision"])==entry-1 and entry<=exit<END
            assert exit-entry<=WIDTH and (not lots or lots[-1].exit<entry)
            if t["reason"]=="time":
                assert exit-entry==WIDTH
            else:
                assert t["reason"]=="stop" and cash(t["net"])<0
            net=cash(t["net"])
            assert net==cash(t["credit"])-cash(t["debit"])
            balance+=net
            assert balance==cash(t["settled"])
            if balance>peak:
                peak,peak_at=balance,exit
            lots.append(Sale(entry,exit,net,t["symbol"],t["reason"]))
        assert len(lots)==int(account["sales"])
        assert balance==cash(account["cash"])==cash(account["remaining_cash"])
        assert balance-BASE==cash(account["gross"])-cash(account["cost"])
        records[k]=(lots,peak,peak_at,balance)
    return records


def sweep(lots,start,end):
    """At an identical instant apply drops and incoming net together. Half-open on the left."""
    changes=defaultdict(int)
    for s in lots:
        changes[s.exit]+=s.amount
        changes[s.exit+WIDTH]-=s.amount
    changes[start+WIDTH]+=0
    value=0
    best=None
    for t in sorted(changes):
        value+=changes[t]
        if start+WIDTH<=t<end and (best is None or value>best[0]):
            best=(value,t)
    return best


def signed(lots):
    return sum(s.amount for s in lots)


def evaluate(lots,start,end):
    best,right=sweep(lots,start,end)
    left=right-WIDTH
    selected=[s for s in lots if left<s.exit<=right]
    assert best==signed(selected)
    first=signed(s for s in lots if start<s.exit<=start+WIDTH)
    cal=[(signed(s for s in lots if t<=s.exit<t+WIDTH),t) for t in range(start,end-WIDTH+1,24)]
    cal_net,cal_start=max(cal,key=lambda x:x[0])
    cal_lots=[s for s in lots if cal_start<=s.exit<cal_start+WIDTH]
    # Only shelves of exact 72h nominal exits can be positive in these archived rows.
    # Therefore any positive fully held result including an entry at left occurs at an exit instant.
    # With strict containment no positive lot can enter; the first 72h provides a zero window.
    assert all(s.exit-s.entry==WIDTH or s.amount<=0 for s in lots)
    event_times=sorted({start+WIDTH}|{s.exit for s in lots if start+WIDTH<=s.exit<end})
    contained=max(signed(s for s in lots if t-WIDTH<=s.entry and t-WIDTH<s.exit<=t) for t in event_times)
    strict=max(signed(s for s in lots if t-WIDTH<s.entry<=s.exit<=t) for t in event_times)
    assert strict==0 and contained<=max([0]+[s.amount for s in lots])
    return dict(sales=len(lots),best_net=usd(best),open_left=iso(left),closed_right=iso(right),
                gap_to_3=usd(GOAL-best),first_72=usd(first),
                open_at_first_end=sum(s.entry<=start+WIDTH<s.exit for s in lots),
                lots=[dict(entry=iso(s.entry),exit=iso(s.exit),symbol=s.ticker,reason=s.reason,
                           net=usd(s.amount)) for s in selected],
                from_before_left=usd(signed(s for s in selected if s.entry<left)),
                from_left_exact=usd(signed(s for s in selected if s.entry==left)),
                max_entry_at_or_after=usd(contained),max_entry_strictly_after=usd(strict),
                calendar_best=usd(cal_net),calendar_first=usd(cal[0][0]),calendar_from=iso(cal_start),
                calendar_until_exclusive=iso(cal_start+WIDTH),calendar_count=len(cal),
                calendar_carried=usd(signed(s for s in cal_lots if s.entry<cal_start)))


def compute():
    records=ledgers()
    out={"accounts":[],"same_dates":[]}
    for k,(lots,peak,at,final) in records.items():
        w,f,m=k
        case=evaluate(lots,START[w],END)
        out["accounts"].append(dict(window=w,feed=f,micro=int(m),high_water=usd(peak),
                                    peak_at=iso(at),final=usd(final),**case))
        if w=="full":
            later=START["restart"]
            sample=[s for s in lots if s.exit>=later]
            carried=[s for s in sample if s.entry<later]
            restart=records["restart",f,m][0]
            assert [s for s in sample if s.entry>=later]==restart
            assert len(carried)==1 and all(s.exit>later for s in carried)
            assert signed(sample)-signed(carried)==signed(restart)
            sub=evaluate(sample,later,END)
            assert sub["best_net"]==evaluate(restart,later,END)["best_net"]
            out["same_dates"].append(dict(feed=f,micro=int(m),full_sales=len(sample),
                restart_sales=len(restart),full_net=usd(signed(sample)),restart_net=usd(signed(restart)),
                full_first_72=sub["first_72"],original_tail_best=sub["best_net"],
                pre_start_entry=iso(carried[0].entry),pre_start_exit=iso(carried[0].exit),
                carry_net=usd(carried[0].amount),carry_symbol=carried[0].ticker))
    return out

