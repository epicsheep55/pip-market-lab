"""Cross-check event sweep with independent hourly Decimal credit/debit prefix sums."""
import csv
import hashlib
import itertools
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import ledger


def read_csv(name):
    source=HERE.parents[3]/"progress50/ideas/round59"/name
    with source.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def dt(text):
    return datetime.strptime(text,"%Y-%m-%dT%H:%MZ")


def controls():
    def fill(exit,net):
        return ledger.Sale(exit-1,exit,net,"fixture","fixture")
    # Negative, positive and concurrent drop/receipt controls.
    assert ledger.sweep([fill(1,-10),fill(73,4)],0,144)==(4,73)
    assert ledger.sweep([fill(1,10),fill(73,4)],0,144)==(10,72)
    assert ledger.sweep([fill(1,-10),fill(55,4)],0,144)==(4,73)
    assert ledger.sweep([fill(2,5),fill(73,8)],0,144)==(13,73)
    assert ledger.sweep([fill(2,5),fill(74,8)],0,144)==(8,74)
    assert ledger.sweep([],0,144)==(0,72)


def independent(records):
    groups=defaultdict(list)
    for row in read_csv("Sales.csv"):
        groups[row["window"],row["feed"],int(row["micro"])].append(row)
    counts=dict(hourly_endpoints=0,calendar_windows=0,meet_target=0,
                balance_at_least_11=0,recorded_sales=0)
    for case in records["accounts"]:
        w,feed,fee=case["window"],case["feed"],case["micro"]
        start=datetime(2025 if w=="full" else 2026,8,1)
        n=(datetime(2026,12,1)-start).days*24
        rows=groups[w,feed,fee]
        flow=[Decimal(0)]*n
        for r in rows:
            i,seconds=divmod((dt(r["exit"])-start).total_seconds(),3600)
            assert seconds==0 and 0<=i<n
            movement=Decimal(r["credit"])-Decimal(r["debit"])
            if movement>0:
                assert dt(r["exit"])-dt(r["entry"])==timedelta(hours=72)
            flow[int(i)]+=movement
        cum=list(itertools.accumulate(flow,initial=Decimal(0)))
        timed=[(cum[h+1]-cum[h-71],h) for h in range(72,n)]
        days=[(cum[h+72]-cum[h],h) for h in range(0,n-71,24)]
        # Stream every signed event in ledger units to verify each hourly
        # total, including stretches between changes and the final calendar day.
        moves=defaultdict(int)
        for r in rows:
            hour=ledger.hour(r["exit"])-ledger.START[w]
            moves[hour]+=ledger.cash(r["net"])
            moves[hour+72]-=ledger.cash(r["net"])
        sums=list(itertools.accumulate(moves[h] for h in range(n)))
        assert all(v*ledger.UNIT==sums[h] for v,h in timed)
        assert all(v*ledger.UNIT==sums[h+71] for v,h in days)
        assert len(days)==case["calendar_count"]
        for spans,field,when,first in (
            (timed,"best_net","closed_right","first_72"),
            (days,"calendar_best","calendar_from","calendar_first")):
            best,h=max(spans,key=lambda item:item[0])
            assert best==Decimal(case[field])
            assert start+timedelta(hours=h)==dt(case[when])
            assert spans[0][0]==Decimal(case[first])==0
        assert len(case["lots"])==1
        assert dt(case["lots"][0]["entry"])==dt(case["open_left"])
        assert dt(case["lots"][0]["exit"])==dt(case["closed_right"])
        assert Decimal(case["from_before_left"])==Decimal(case["max_entry_strictly_after"])==0
        assert Decimal(case["best_net"])==Decimal(case["max_entry_at_or_after"])
        assert Decimal(case["calendar_carried"])==Decimal(case["calendar_best"])
        assert Decimal(case["best_net"])==Decimal(case["calendar_best"])
        assert 8+cum[-1]==Decimal(case["final"])
        assert 8+max(cum)==Decimal(case["high_water"])
        peak_index=cum.index(max(cum))
        assert dt(case["peak_at"])==start+timedelta(hours=max(0,peak_index-1))
        counts["meet_target"]+=sum(v>=3 for v,h in timed)
        counts["balance_at_least_11"]+=int(8+max(cum)>=11)
        counts["hourly_endpoints"]+=len(timed)
        counts["calendar_windows"]+=len(days)
        counts["recorded_sales"]+=len(rows)
    for attr in records["same_dates"]:
        key=attr["feed"],attr["micro"]
        old=groups["full",*key]
        later=groups["restart",*key]
        detailed=lambda r:{k:z for k,z in r.items() if k not in ("settled","window")}
        original=[r for r in old if dt(r["exit"])>=datetime(2026,8,1)]
        assert len(original)==len(later)+1 and dt(original[0]["entry"])<datetime(2026,8,1)
        assert list(map(detailed,original[1:]))==list(map(detailed,later))
        assert Decimal(attr["full_net"])-Decimal(attr["restart_net"])==Decimal(original[0]["net"])
    assert counts==dict(hourly_endpoints=57888,calendar_windows=2420,meet_target=0,
                        balance_at_least_11=0,recorded_sales=420)
    return counts


def results():
    controls()
    data=ledger.compute()
    data["independent"]=independent(data)
    return data


def verify():
    if not (__debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site):
        raise RuntimeError("use Python 3.12 -B -I -S")
    for name,pin in json.loads((HERE/"Pins.json").read_bytes()).items():
        assert hashlib.sha256((HERE/name).read_bytes()).hexdigest()==pin,name
    data=results()
    assert data==json.loads((HERE/"Result.json").read_bytes())
    assert data["accounts"]==read_summary()
    print(json.dumps(data["independent"],sort_keys=True))


def read_summary():
    with (HERE/"Summary.csv").open(encoding="utf-8",newline="") as f:
        rows=list(csv.DictReader(f))
    for row in rows:
        for k in ("micro","sales","open_at_first_end","calendar_count"):
            row[k]=int(row[k])
        row["lots"]=json.loads(row["lots"])
    return rows


if __name__=="__main__":
    verify()
