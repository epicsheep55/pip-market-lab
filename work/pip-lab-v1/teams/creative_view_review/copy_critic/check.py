"""Check the selected comparisons and evidence behind account captions. Offline."""
import csv
import io
import json
import re
import sys
from datetime import date
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path

here = Path(__file__).resolve().parent
lab = here.parents[2]
tag = sys.argv[1] if len(sys.argv)>1 else "825e61914e62"
assert re.fullmatch(r"[0-9a-f]{12}",tag)
captured = json.loads((here / f"Capture-{tag}.json").read_bytes())
assert captured["sha256"] == sha256((lab / f"creative_view/Panel-{tag}.html").read_bytes()).hexdigest()
out = {"preview":captured["sha256"],"inputs":{},"states":{}}


def read(rel):
    data = (lab / rel).read_bytes()
    out["inputs"][rel] = sha256(data).hexdigest()
    return json.loads(data) if rel.endswith(".json") else list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))


def number(s):
    return D(s.replace("−","-").replace("$","").replace(",","")) * 1000000


def select(items,w,c,m):
    return [r for r in items if r["window"]==w and r["cost"]==c and r["mode"]==m and not r["excluded"]]


accounts=read("three_places/Accounts.json")
sales=read("three_places/Sales.csv")
declined=read("three_places/Declined.csv")
daily=read("three_places/Daily.csv")
minimum=read("three_places/Reference.json")["market"]
sizes=read("teams/creative_resize/Accounts.csv")
assert len(minimum)==12 and all(D(row["notional"][0]["minNotional"])==
       (1 if row["symbol"]=="DOGEUSDT" else 5) for row in minimum)
out["minimum_check_dates"]=sorted({r["asof"][:10] for r in minimum})
for view in captured["states"]:
    w,c,m=view["period"],view["cost"],view["mode"]
    key=f"{w}-{c}-{m}"
    a,=select(accounts,w,c,m)
    other = "Keep" if m in {"Hold","BTC"} else "Hold"
    b,=select(accounts,w,c,other)
    alt,=select(accounts,w,"standard" if c=="stress" else "stress",m)
    ledger = select(sales,w,c,m)
    refusals = select(declined,w,c,m)
    days = select(daily,w,c,m)
    positions = len({r["entry"] for r in ledger})
    names={"BTC":"Hold BTC","Hold":"Hold three","Keep":"Keep","Replace":"Replace","Reset":"Reset"}
    assert (view["mainKey"],view["otherKey"]) == (names[m],names[other])
    assert number(view["gain"]) == sum(int(r["gross"]) for r in ledger)
    assert -number(view["costs"]) == sum(int(r["costs"]) for r in ledger)
    assert number(view["net"]) == sum(int(r["net"]) for r in ledger) == a["net"]
    assert number(view["without"]) == a["net"] - max(int(r["net"]) for r in ledger)
    assert abs(number(view["balance"])-a["final"])<=50 and a["final"] == a["net"]+8000000
    assert view["win"] == f'{a["wins"]} of {len(ledger)}'
    assert view["drawdown"] == f'−{a["drawdown_pct"]:.2f}%'
    assert f"{positions} entry date" in view["evidence"]
    assert f'after {alt["sales"]} sale' in view["evidence"]
    amounts=re.findall(r"\$[0-9.,]+",view["evidence"])
    assert any(abs(number(v)-alt["final"])<=50 for v in amounts)
    assert any(abs(number(v)-abs(a["final"]-b["final"]))<=50 for v in re.findall(r"\$[0-9.,]+", view["reason"]))
    if refusals:
        first=date.fromisoformat(refusals[0]["date"])
        assert len(ledger) and max(r["entry"] for r in ledger)<first.isoformat()
        assert f"{first.day} "+first.strftime("%b %Y").replace("Sep ","Sept ") in view["reason"]
        assert view["declines"] == f"{len(refusals)} on {len({r['date'] for r in refusals})} dates"
    else:
        assert view["declines"]=="0"
    assert int(days[0]["equity"])==number(re.findall(r"\$[0-9.]+",view["first"])[0].rstrip("."))
    assert int(days[-1]["equity"])==number(re.findall(r"\$[0-9.]+",view["last"])[0].rstrip("."))
    amounts = [number(x) for x in re.findall(r"\$[0-9.]+",view["sizes"])]
    models=[next(x for x in select(sizes,w,c,arm) if x["haircut"]=="0")
            for arm in ["Fixed62","Fixed42","Flexible"]]
    assert all(abs(n-int(r["final"]))<=50 for n,r in zip(amounts,models,strict=True))
    out["states"][key]={"entry_dates":positions,"sales":len(ledger),"refusals":len(refusals),
                        "contains_1_sales":any("1 sales" in s and re.search(r"\b1 sales",s)
                                                for s in [view["evidence"],view["vote"]])}
assert len(out["states"])==20
assert "Keep $10.231908" in captured["index335"]
out["core_custody_assumed_text"]="Separate custody was assumed" in captured["static"]
out["reproduced_early_higher_replace"]=8000000+sum(int(r["net"]) for r in select(sales,"early","stress","Replace"))
target=here/f"Checks-{tag}.json"
if not target.exists():
    with target.open("x",encoding="utf-8") as f:
        json.dump(out,f,indent=2)
        f.write("\n")
assert json.loads(target.read_bytes())==out
print("20 account states and tied controls matched. Singular/plural wording issues:",
      sum(s["contains_1_sales"] for s in out["states"].values()))
