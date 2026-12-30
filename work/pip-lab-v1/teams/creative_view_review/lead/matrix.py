"""Join the independent calculations by UTC date, then cover all one-button transitions."""
import csv
from collections import Counter,defaultdict
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE=Path(__file__).resolve().parent
TEAM=HERE.parent


def read(name):
    return json.loads((TEAM/name).read_bytes())


def differences(a,b):
    positions=["window","cost","mode"]
    return [name for name,left,right in zip(positions,a.split("/"),b.split("/"),strict=True) if left!=right]


def tour(keys):
    edges={k:[s for s in keys if len(differences(k,s))==1] for k in keys}
    expected={(k,s) for k in keys for s in edges[k]}
    assert len(expected)==120 and all(len(v)==6 for v in edges.values())
    pending=["later/standard/Keep"]
    reverse=[]
    while pending:
        current=pending[-1]
        if edges[current]:
            pending.append(edges[current].pop())
        else:
            reverse.append(pending.pop())
    path=list(reversed(reverse))
    steps=list(zip(path,path[1:]))
    assert path[0]==path[-1] and len(steps)==120 and set(steps)==expected
    counts=Counter(differences(a,b)[0] for a,b in steps)
    assert counts=={"mode":80,"window":20,"cost":20}
    return path


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    raw=read("lead/Schedules.json")
    reference=read("result_math/Reference.json")
    rebuilt=read("chart_gaps/Rebuilt.json")
    data=json.loads(subprocess.check_output([sys.executable,"-B","-I","-S",
                      str(TEAM/"chart_gaps/rebuild.py"),"--points"]))
    rows=defaultdict(list)
    with (TEAM/"result_math/Points.csv").open(encoding="utf8",newline="") as source:
        for r in csv.DictReader(source):
            k="/".join(r[field] for field in ("window","cost","mode"))
            rows[k].append(r)
    for key,panel in raw["states"].items():
        window,cost,mode=key.split("/")
        independent=reference["periods"][window][cost]["views"][mode]
        for field in ("final","net","fees","sales","wins","gross","drawdown_pct"):
            assert panel[field]==independent[field],(key,field)
        assert panel["declined_mondays"]==independent["distinct_declined_dates"]
        assert panel["number_entry_dates"]==independent["entry_dates"]
        assert panel["review_mondays"]==independent["eligible_mondays"]
        assert panel["daily_closes"]==len(rows[key])==len(data[key])
        for point,mark,control in zip(rows[key],data[key],data[window+"/"+cost+"/Hold"],strict=True):
            assert point["date_utc"]==mark[0]==control[0]
            assert [int(point[k]) for k in ("equity","settled","free")]==mark[1:4]
            assert int(point["hold_three"])==control[1] and int(point["cash_control"])==8_000_000
        assert panel["final"]==data[key][-1][1]
    for window in ("early","later"):
        pair=raw["matched_sales"][window+"/Keep"]
        ref=reference["keep_common"][window]
        for a,b in [("common","shared_sales"),("through","through"),("standard_only_sales","standard_only"),
                    ("standard_only_net","standard_only_net"),("standard_on_common","standard_capital"),
                    ("stress_on_common","higher_capital")]:
            assert pair[a]==ref[b]
    assert set(rebuilt["paths"])==set(data)
    report={"selectable_closes":sum(len(data[k]) for k in raw["states"]),"including_cash":sum(map(len,data.values())),
            "button_route":tour(list(raw["states"])), "sources":{p:hashlib.sha256((TEAM/p).read_bytes()).hexdigest()
                for p in ["lead/Schedules.json","lead/matrix.py","result_math/Points.csv",
                          "result_math/Reference.json","chart_gaps/Rebuilt.json"]}}
    encoded=(json.dumps(report,indent=2)+"\n").encode()
    dest=HERE/"Matrix.json"
    if dest.exists():
        assert dest.read_bytes()==encoded,"Retain the original and check changes separately"
    else:
        with dest.open("xb") as f:
            f.write(encoded)
    print(report["selectable_closes"],"matched selectable marks.",len(report["button_route"])-1,"directed transitions.")


if __name__=="__main__":
    main()
