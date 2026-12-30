"""Reconcile the original sealed results, all worker ledgers and independent prices."""
from pathlib import Path
import hashlib, csv, io, json, math, base64, sys
from decimal import Decimal as D

HERE=Path(__file__).resolve().parent
LAB=HERE.parent
ROOT=LAB.parents[1]
PAGE=ROOT/"outputs/Pip-Day/Simulations.html"
FEE=LAB/"teams/raceaudit/fees"
ROUND=LAB/"run01"
SCHEMES={"standard":(20,3100),"lower":(10,310),"stress":(50,6200)}
DATES={"majors":("2026-02","2026-08"),"solana":("2026-06","2026-12")}
H=lambda b:hashlib.sha256(b).hexdigest()
sign=lambda n:(n>0)-(n<0)


def check(ok):
    if not ok:
        raise ValueError("inconsistent result")


def safe(path):
    check(path==path.resolve() and path.is_relative_to(ROOT))
    return path


def bound(path,digest):
    b=safe(path).read_bytes()
    check(H(b)==digest)
    return b


def once(path,b):
    safe(path)
    if not path.exists():
        with path.open("xb") as stream:stream.write(b)
    check(path.read_bytes()==b)
    return H(b)


def verify():
    raw=json.loads(bound(ROUND/"receipt.json","d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e"))
    check(raw["digest"]=="01ae3c4c1905c2eaf96897c562fcb1ad9a0ad4fc260c80b824b34848256e415b")
    original=json.loads(bound(ROUND/"outcomes.json",raw["digest"]))
    rows={"{group}-{id:02}-{phase}-{scenario}".format(**r):r for r in original}
    check(len(rows)==len(original)==216)
    audit=json.loads(bound(FEE/"receipt.json","ad8c409149af9002afebfb85cfaa695f459f558d1ec95166b96e51ff10573608"))
    data=bound(FEE/"reconciliation.csv",audit["reconciliation_sha256"]).decode("utf-8")
    lines=list(csv.DictReader(io.StringIO(data)))
    exact={r["case"]:r for r in lines}
    check(len(lines)==216 and exact.keys()==rows.keys())
    output={s:[] for s in SCHEMES}
    seen=set()
    for proof in sorted(raw["records"],key=lambda x:x["worker"]):
        i=proof["worker"]
        record=json.loads(bound(ROUND/f"arm-{i:02}.json",proof["sha"]))
        check(record["arm"]==i and record["plan"]==raw["plan"])
        for group in DATES:
            book=record["books"][group]
            check(book["id"]==i and len(book["outcomes"])==9)
            for with_trades in book["outcomes"]:
                row=with_trades.copy()
                transactions=row.pop("trades")
                label="{group}-{id:02}-{phase}-{scenario}".format(**row)
                check(label not in seen and rows[label]==row and group==row["group"] and row["id"]==i)
                seen.add(label)
                mode=row["scenario"]
                check(SCHEMES[mode]==(row["bps"],row["fee"]))
                comp=exact[label]
                cash=8000000
                gross=0
                for order in transactions:
                    size,ratio,pnl,balance=order[5:]
                    cash+=pnl
                    check(cash==balance)
                    gross+=math.floor(size*ratio)-size
                net=cash-8000000
                check(len(transactions)==row["n"]==int(comp["n"]) and net==row["closed_net"]==int(comp["reported_closed"]))
                check(gross-net==row["cost_total"]==int(comp["total_cost_stored"]))
                check(int(comp["exact_closed"])+int(comp["total_cost_exact"])==int(comp["exact_gross"]))
                unknown=row["unresolved"] is not None
                check(unknown==(comp["unresolved"]=="True") and unknown==(row["net"] is None) and unknown==(comp["reported_final"]==""))
                if row["phase"]!="later":continue
                check((row["start"],row["end"])==DATES[group])
                if not unknown:
                    check(net==row["net"]==int(comp["reported_final"]))
                    check(sign(net)==sign(int(comp["exact_closed"])) and sign(gross)==sign(int(comp["exact_gross"])))
                    check(net<gross and net!=0 and gross!=0)
                state="unknown" if unknown else "gain" if net>0 else "cost" if gross>0 else "price"
                output[mode].append(dict(team=group,rule=i,label=book["label"],state=state,
                    trades=row["n"],before=None if unknown else gross,after=row["net"],cost=None if unknown else gross-net))
    check(seen==set(rows))
    for s,arr in output.items():
        check(len(arr)==24 and all(len([q for q in arr if q["team"]==group])==12 for group in DATES))
        print(s, {k:sum(q["state"]==k for q in arr) for k in ("price","cost","gain","unknown")})
    return output


def render(data):
    base=safe(HERE/"view.html").read_text(encoding="utf-8")
    font=bound(LAB.parent/"pip-marks/dashboard/web/manrope.woff2","8c2def024c1bf31aacf3624ae3c4d701269b4ec3dc765c04830839f0d36b2d9e")
    check(base.count("@@FONT@@")==base.count("@@ROWS@@")==1)
    body=json.dumps(data,sort_keys=True,ensure_ascii=True,separators=(",",":"))
    check("<" not in body and ">" not in body)
    return base.replace("@@FONT@@",base64.b64encode(font).decode()).replace("@@ROWS@@",body).encode()


if __name__=="__main__":
    check(sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode)
    mode=sys.argv[1]
    scores=verify()
    d=once(HERE/"Outcomes.json",(json.dumps(scores,indent=2,sort_keys=True)+"\n").encode())
    print("checked",d)
    if mode=="count":sys.exit(0)
    page=render(scores)
    f=HERE/PAGE.name
    if mode=="stage":
        print("stage",once(f,page))
    else:
        check(mode in ("publish","verify"))
        h=sys.argv[2]
        check(bound(f,h)==page)
        stage=json.loads(safe(HERE/"stage.json").read_bytes())
        check(stage["page"]==h and stage["requests"]==0 and stage["checks"]>=100)
        if mode=="publish":once(PAGE,page)
        check(bound(PAGE,h)==page)
        print(mode,h)
