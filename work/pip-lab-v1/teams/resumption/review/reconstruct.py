"""Independent sealed run and PIP-47 control-prefix verification."""
from collections import Counter, defaultdict
import datetime as dt
from hashlib import sha256
import json
import sys
from model import (HERE, TEST, FROZEN, PLAN, RECEIPT, COSTS, START, prior_rows, account, compact, digest,
                   iso, need, packed, persist, scenarios, validate_sources)

ID=("mode","group","window","rule","scenario","omitted")


def seal():
    validate_sources()
    need(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode)
    sig=dict(protocol=PLAN,records=RECEIPT,reader=FROZEN,files={f:digest(HERE/f) for f in
             ("model.py","challenge.py","checks.json","reconstruct.py")})
    path=HERE/"freeze.json"
    if not path.exists():
        persist("freeze.json",packed(dict(at=dt.datetime.now(dt.UTC).isoformat(),sealed=sig)))
    need(json.loads(path.read_bytes())["sealed"]==sig)
    return digest(path)


def source():
    entry=TEST/"Code.json"
    record=json.loads(entry.read_bytes())["sealed"]
    need(record["plan"]==PLAN)
    for f,h in record["files"].items():
        need(digest(TEST/f)==h)
    return digest(entry)


def tag(r):
    return "|".join(r[k] for k in ID[1:])


def ident(k):
    return dict(zip(ID,k.split("|")))


def relevant(row):
    return row["window"]=="full" or (not row["omitted"] and row["scenario"]=="standard")


def as_csv(row):
    return {name:"" if val is None else str(val) for name,val in row.items()}


def same(row,expected,key):
    if row!=as_csv(expected):
        diff=[(name,row.get(name),as_csv(expected).get(name)) for name in row.keys()|expected.keys()
              if row.get(name)!=as_csv(expected).get(name)]
        raise AssertionError((key,diff[:7]))


def prior_event(m, key, e):
    name=ident(key)
    name.pop("mode")
    purchase=name["scenario"]
    fields=("symbol","reason","stake","paid","received","raw","net","friction","cash","extensions")
    out={**name,**{field:e[field] for field in fields}}
    out.update(decision=m.ts(e["decision"]),entry=m.ts(e["entry"]),exit=m.ts(e["exit"]),
               duration=e["exit"]-e["entry"],ratio=round(e["ratio"],12),
               entry_utc=iso(m.ts(e["entry"])),exit_utc=iso(m.ts(e["exit"])))
    baseline=None
    if e["extensions"]:
        op=m.open[e["symbol"]]
        baseline=account(e["stake"],op[e["entry"]+96]/op[e["entry"]],purchase)["net"]
    out["original_net"]=baseline
    out["extension_delta"]=None if baseline is None else e["net"]-baseline
    return out


def holds(m, key, start, end, r):
    args=ident(key)
    cases={"btc":("BTCUSDT",start+1,620000)}
    first=r["events"][0] if r["events"] else r["unknown"]
    cases["first"]=(first["symbol"],first["entry"],first["stake"]) if first else None
    for ref, info in cases.items():
        lead={n:args[n] for n in ("group","window","scenario")}
        if info is None:
            yield {**lead,"reference":ref,**{n:None for n in
                    ("symbol","entry","exit","stake","missing_hours","first_gap","net","endpoint_net",
                     "entry_utc","exit_utc","gap_utc")}}
            continue
        asset,t,p=info
        bars=m.open[asset]
        invalid=[i for i in range(t,end) if not bars[i]]
        endpoint=None
        if bars[t] and bars[end-1]:
            endpoint=account(p,bars[end-1]/bars[t],args["scenario"])["net"]
        gap=m.ts(invalid[0]) if invalid else None
        yield dict(**lead,reference=ref,symbol=asset,entry=m.ts(t),exit=m.ts(end-1),stake=p,
                   missing_hours=len(invalid),first_gap=gap,net=None if invalid else endpoint,
                   endpoint_net=endpoint,entry_utc=iso(m.ts(t)),exit_utc=iso(m.ts(end-1)),gap_utc=iso(gap))


def refkey(row):
    return tuple(row[x] for x in ("group","window","scenario","reference"))


def main():
    code=source()
    frozen=seal()
    old={tag(r):r for r in prior_rows("cases") if relevant(r)}
    need(len(old)==232)
    tape=defaultdict(list)
    for event in prior_rows("trades"):
        if tag(event) in old:
            tape[tag(event)].append(event)
    references={refkey(r):r for r in prior_rows("passive") if r["window"]=="full" or r["scenario"]=="standard"}
    by_key={}
    prefixes=Counter()
    for k,m,left,right,r in scenarios():
        mode, prior=k.split("|",1)
        row=old[prior]
        target=tape[prior]
        gaps=r["gaps"]
        need(len(target)==int(row["sales"]))
        prefixes["checks"]+=1
        if gaps:
            lead=gaps[0]
            qty=int(row["sales"])
            same({x:row[x] for x in ("unpriced_at","open_entry","open_symbol","open_stake",
                 "open_extensions","cash","closed_net")},dict(unpriced_at=m.ts(lead["missing"]),
                 open_entry=m.ts(lead["entry"]),open_symbol=lead["symbol"],open_stake=lead["stake"],
                 open_extensions=lead["extensions"],cash=lead["cash"],
                 closed_net=sum(e["net"] for e in r["events"][:qty])),k)
            need(sum(e["exit"]<lead["missing"] for e in r["events"])==qty,k)
            prefixes["first_gap"]+=1
        else:
            need(not row["unpriced_at"] and len(target)==len(r["events"]))
            need(r["cash"]==int(row["cash"]) and r["net"]==int(row["net"]),k)
            prefixes["complete"]+=1
        for prior_sale,now in zip(target,r["events"]):
            same(prior_sale,prior_event(m,k,now),k)
        prefixes["sales"]+=len(target)
        item=compact(m,r)
        name=ident(k)
        if name["rule"]=="renew" and not name["omitted"]:
            benchmark=list(holds(m,k,left,right,r))
            for ref in benchmark:
                same(references[refkey(ref)],ref,k)
                prefixes["references"]+=1
            item["passive"]=benchmark
        need(k not in by_key)
        by_key[k]=item
    need(len(by_key)==928 and all(n%4==0 for n in prefixes.values()))
    checks={k:v//4 for k,v in prefixes.items()}
    need(checks["references"]==len(references))
    need(code==source() and frozen==seal())
    payload=packed(dict(code=code,frozen=frozen,controls=checks,runs=by_key))
    persist("independent.json",payload)
    print(len(by_key),"replays",dict(checks),sha256(payload).hexdigest())


if __name__=="__main__":
    print(seal()) if sys.argv[1:]==["seal"] else main()
