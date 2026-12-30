"""Independent integer reconstruction of the 84 frozen one-purchase paths."""
from datetime import datetime, UTC
from fractions import Fraction
from hashlib import sha256
from io import StringIO
from pathlib import Path
from collections import Counter
import csv
import json
import re
import runpy
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[3]
NAMES = "BNB BTC ETH SOL TAO XRP ZEC".split()
PERIODS = {"early": ("2024-07-08","2025-07-25"),
           "later": ("2025-08-01","2026-12-28"),
           "recent": ("2026-08-01","2026-12-28")}
PINS = {
    "progress50/ideas/round15/Plan.md": "f0fa96894fdf85215121527105d9cb5d49ac87e4e36a1644a2aadd929c1cd73a",
    "progress50/timing/Plan.md": "0ce438f681e54773ee463ee53d1380b43d130ebe432663a5c1f446155995cf8a",
    "teams/quantity_hold/Rules.json": "92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e",
    "progress50/support/prepare_v2.py": "ac0430ec94ea318f04bdea26c2572cc363e2c3b3a77bac661a504bea3566002a",
    "progress50/transfer/history.py": "482726a4a9406b89d73ab176d1e5495b4d5622f8f64c0855340007a9a0ad769b",
    "progress50/transfer/Receipt.json": "4d5f4f733c8659f12fce53b3226401b55c76320b462f76aefaa44a3d219b1315",
    "venue_public/Manifest.json": "da449729bfeef5bb1034803abc99d4a430e14d4cd274070e8d202f8c4d60879e",
}
FIELDS = ("period micro symbol mode status prior_ok entry_ok units buy principal debit "
          "exit reason sell gross_sale credit net cash hours missing_marks").split()
# Prices and units carry 18 decimal places. Cash carries 39, including commission.
S = 10**18
V = S*S
M = V*1000
CAP = min(62*M//100, 8*M//10, 82*M//100)
FLOOR = 42*V//100


def digest(raw):
    return sha256(raw).hexdigest()


def checked(path, pin):
    assert path == path.resolve() and path.is_file()
    raw = path.read_bytes()
    assert digest(raw) == pin, path.name
    return raw


def keep(name, payload, create):
    path = HERE/name
    if create and not path.exists():
        with path.open("xb") as out:
            out.write(payload)
    assert path.read_bytes() == payload, name
    return digest(payload)


def seal(create):
    for name, pin in PINS.items():
        checked(LAB/name,pin)
    frozen = dict(script=digest(Path(__file__).read_bytes()), inputs=PINS,
                  cases=[[p,m,s,*PERIODS[p]] for p in PERIODS for m in (0,200) for s in NAMES],
                  modes=["hold","stop"], columns=FIELDS)
    return keep("Freeze.json",(json.dumps(frozen,indent=2)+"\n").encode(),create)


def number(value):
    exact = Fraction(str(value))*S
    assert exact.denominator == 1 and exact > 0
    return exact.numerator


def fmt(value, scale=S):
    whole, rem = divmod(abs(value),scale)
    decimals = str(rem).zfill(len(str(scale))-1).rstrip("0")
    return ("-" if value < 0 else "") + str(whole) + ("."+decimals if decimals else "")


def epoch(day):
    return int(datetime.fromisoformat(day).replace(tzinfo=UTC).timestamp())//3600


def iso(h):
    return datetime.fromtimestamp(3600*h,UTC).strftime("%Y-%m-%dT%H:00Z")


def valid_bar(items):
    op,hi,lo,cl = map(number,items)
    assert 0 < lo <= min(op,cl) <= max(op,cl) <= hi
    return op,hi,lo,cl


def venue_rows(raw, start, end):
    source = csv.reader(StringIO(raw.decode("ascii")),strict=True)
    assert next(source) == "epoch open high low close volume turnover".split()
    bars = {}
    for i,row in enumerate(source):
        h = start+i
        assert len(row)==7 and row[0]==str(h*3600) and h<end
        assert all(len(x)<=72 and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,3})?",x)
                   for x in row[1:])
        assert Fraction(row[5])>0 and Fraction(row[6])>0
        bars[h] = valid_bar(row[1:5])
    assert len(bars)==end-start
    return bars


def source_data():
    # Only the archive loader is reused. All sizing, marks and exits are local.
    history = runpy.run_path(str(LAB/"progress50/transfer/history.py"))
    tape, audit = history["other"]()
    receipt = json.loads(checked(LAB/"progress50/transfer/Receipt.json",PINS["progress50/transfer/Receipt.json"]))
    assert json.loads(json.dumps(audit)) == receipt["extra_archive"]
    start,end = map(epoch,PERIODS["early"])
    assert tape.zero == start-168 and tape.end >= end
    for name in NAMES:
        bars = {h:valid_bar(tape.bar(name+"USDT",h)[:4]) for h in range(start-168,end)}
        yield "early",name,bars
    del tape, bars
    manifest = json.loads(checked(LAB/"venue_public/Manifest.json",PINS["venue_public/Manifest.json"]))
    assert set(manifest["files"]) == {s+".csv" for s in NAMES}
    start,end = map(epoch,PERIODS["later"])
    for name in NAMES:
        raw = checked(LAB/"venue_public"/(name+".csv"),manifest["files"][name+".csv"])
        bars = venue_rows(raw,start-168,end)
        yield "later",name,bars
        yield "recent",name,bars


def violations(r, q, p):
    checks = (("zero_price",p<=0), ("tick",p%r["tick"]!=0),
              ("base_min",q<r["minimum"]), ("base_max",q>r["maximum"]),
              ("base_step",q%r["step"]!=0), ("min_funds",q*p<r["min_funds"]*S),
              ("quote_min",q*p<r["quote_min"]*S), ("quote_max",q*p>r["quote_max"]*S))
    return [k for k,v in checks if v]


def sell_price(reference100, tick):
    # Reference in hundredths of a price quantum keeps the 85% boundary exact.
    return ((reference100*999)//(100000*tick))*tick


def size(r, ref, fixed):
    tick, step = r["tick"], r["step"]
    price = -((-1001*ref)//(1000*tick))*tick
    q = ((CAP-fixed)//(1001*price*step))*step
    principal = q*price
    debit = 1001*principal + fixed
    assert debit<=CAP<debit+1001*price*step
    assert (price-tick)*1000 < 1001*ref <= price*1000
    stress = sell_price(85*price,tick)
    reasons = violations(r,q,price)
    if principal < FLOOR:
        reasons.append("lot_floor")
    reasons.extend("stress_"+x for x in violations(r,q,stress))
    return dict(q=q, price=price, principal=principal, debit=debit, stress=stress,
                ok=int(not reasons), reasons="|".join(reasons))


def finish(r, bars, entry, end, fixed, ticket, stop):
    assert ticket["ok"] and entry < end
    q, threshold100 = ticket["q"], 85*ticket["price"]
    details = dict(units=fmt(q),buy=fmt(ticket["price"]),
                   principal=fmt(ticket["principal"],V),debit=fmt(ticket["debit"],M))
    missing = 0
    for t in range(entry,end):
        if t not in bars:
            return dict(details,status="unresolved",missing_marks=missing+1),dict(issue="missing_bar")
        op,hi,lo,cl = bars[t]
        if t == end-1:
            reason, reference100 = "time", 100*op
        elif stop and 100*lo<=threshold100:
            reason, reference100 = "stop", min(100*op,threshold100)
        else:
            missing += int(bool(violations(r,q,sell_price(100*cl,r["tick"]))))
            continue
        px = sell_price(reference100,r["tick"])
        blocked = violations(r,q,px)
        evidence = dict(threshold=fmt(threshold100,100*S) if stop else "",
                        trigger_low=fmt(lo) if reason=="stop" else "",
                        opening=fmt(op),reference=fmt(reference100,100*S),sale_units=fmt(q),
                        issue="|".join(blocked + (["invalid_mark"] if missing else [])))
        if missing or blocked:
            return dict(details,status="unresolved",missing_marks=missing),evidence
        gross = px*q
        credit = 999*gross-fixed
        net = credit-ticket["debit"]
        result = dict(details,status="closed",exit=iso(t),reason=reason,sell=fmt(px),
                      gross_sale=fmt(gross,V),credit=fmt(credit,M),net=fmt(net,M),
                      cash=fmt(8*M+net,M),hours=t-entry,missing_marks=0)
        assert gross*ticket["price"]==px*ticket["principal"]
        assert Fraction(result["gross_sale"])==Fraction(result["units"])*Fraction(result["sell"])
        assert Fraction(result["cash"])==8-Fraction(result["debit"])+Fraction(result["credit"])
        return result,evidence
    raise ValueError("No terminal hour")


def pair(r, bars, start, end, micro):
    fixed = micro*M//1_000_000
    gates = []
    for label,t,field in (("prior",start-1,3),("entry",start+1,0)):
        ref = bars[t][field]
        ticket = size(r,ref,fixed)
        gates.append(dict(gate=label,utc=iso(t),reference=fmt(ref),ok=ticket["ok"],
                          units=fmt(ticket["q"]),buy=fmt(ticket["price"]),
                          principal=fmt(ticket["principal"],V),debit=fmt(ticket["debit"],M),
                          stress=fmt(ticket["stress"]),reasons=ticket["reasons"]))
    paths = []
    for mode in ("hold","stop"):
        result = dict(mode=mode,prior_ok=gates[0]["ok"],entry_ok=gates[1]["ok"])
        if result["prior_ok"] and result["entry_ok"]:
            sold,evidence = finish(r,bars,start+1,end,fixed,ticket,mode=="stop")
            result.update(sold)
        else:
            result.update(status="unavailable",missing_marks=0)
            evidence = dict(issue="unavailable")
        paths.append((result,evidence))
    assert paths[0][0].get("units")==paths[1][0].get("units")
    return gates,paths


def selftest():
    rule = {key:number(value) for key,value in dict(minimum=".001",maximum=10,step=".001",
            tick=".01",quote_min=".1",min_funds=".1",quote_max=10).items()}
    plain = valid_bar([100]*4)
    bars = {t:plain for t in range(-1,5)}
    gates,paths = pair(rule,bars,0,5,0)
    assert gates[0]["buy"]=="100.1" and gates[1]["units"]=="0.006"
    assert gates[0]["stress"]=="84.99" and gates[0]["debit"]=="0.6012006"
    assert paths[0][0]["hours"]==3 and paths[0][0]["sell"]=="99.9"
    assert paths[0][0]["cash"]=="7.9976"
    assert pair(rule,bars,0,5,200)[1][1][0]["cash"]=="7.9972"
    for t in (-1,1):
        g,out = pair(rule,{**bars,t:valid_bar([350]*4)},0,5,0)
        assert [x["ok"] for x in g] == ([0,1] if t==-1 else [1,0])
        assert all(v["status"]=="unavailable" and "cash" not in v for v,_ in out)
    assert not size({**rule,"quote_min":number(".56")},number(100),0)["ok"]
    assert not size(rule,number(800),0)["ok"]
    boundary = {**bars,1:valid_bar([100,100,"85.085",100])}
    out = pair(rule,boundary,0,5,0)[1][1][0]
    assert out["hours"]==0 and out["reason"]=="stop" and out["sell"]=="84.99"
    gap = {**bars,2:valid_bar([80]*4)}
    out = pair(rule,gap,0,5,0)[1][1][0]
    assert out["hours"]==1 and out["sell"]=="79.92"
    last = {**bars,4:valid_bar([100,101,50,55])}
    assert pair(rule,last,0,5,0)[1][1][0]["reason"]=="time"
    for case in ({t:b for t,b in bars.items() if t!=2}, {**bars,3:valid_bar([1]*4)},
                 {**bars,4:valid_bar([1]*4)}):
        result = pair(rule,case,0,5,0)[1][0][0]
        assert result["status"]=="unresolved" and "cash" not in result and "debit" in result
    header = b"epoch,open,high,low,close,volume,turnover\n"
    ok = b"0,10,11,8,9,5,50\n"
    second = b"3600,10,11,8,9,5,50\n"
    assert len(venue_rows(header+ok+second,0,2))==2
    for invalid in (header+ok+ok, header+ok,header+b"0,10,9,8,9,5,50\n"+second,
                    header+b"0,10,11,8,9,0,1\n"+second,header+b"0,10,11,8,nan,5,50\n"+second,
                    header+b"0,10,11,8,9/1,5,50\n"+second,header+second+ok):
        try:
            venue_rows(invalid,0,2)
        except (AssertionError,ValueError):
            pass
        else:
            raise ValueError("Malformed source accepted")
    print("Synthetic gate, stop, marks, sales and malformed input checks passed")


def output(name, rows, columns, save):
    buf = StringIO(newline="")
    writer = csv.DictWriter(buf,fieldnames=columns,lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    print(name,len(rows),keep(name,buf.getvalue().encode("ascii"),save))


def run(save):
    raw = json.loads(checked(LAB/"teams/quantity_hold/Rules.json",PINS["teams/quantity_hold/Rules.json"]))
    assert list(raw)==NAMES
    rules = {s:{k:number(v) for k,v in rule.items()} for s,rule in raw.items()}
    results, diagnostics, exits = [],[],[]
    for period,symbol,bars in source_data():
        start,end = map(epoch,PERIODS[period])
        assert all(t in bars for t in range(start-168,end))
        for micro in (0,200):
            key = dict(period=period,micro=micro,symbol=symbol)
            gates,paths = pair(rules[symbol],bars,start,end,micro)
            diagnostics.extend(dict(key,**g) for g in gates)
            for values,detail in paths:
                results.append(dict(key,**values))
                exits.append(dict(key,mode=values["mode"],**detail))
    assert len(results)==len(diagnostics)==len(exits)==84
    assert len({tuple(x[k] for k in FIELDS[:4]) for x in results})==84
    results.sort(key=lambda x:(list(PERIODS).index(x["period"]),x["micro"],x["symbol"],x["mode"]))
    output("Results.csv",results,FIELDS,save)
    output("Gates.csv",diagnostics,list(diagnostics[0]),save)
    output("Exits.csv",exits,"period micro symbol mode threshold trigger_low opening reference sale_units issue".split(),save)
    print("Paths",Counter(r["status"] for r in results))
    print("Gates",Counter((r["prior_ok"],r["entry_ok"]) for r in results if r["mode"]=="hold"))
    print("Sales",Counter(r.get("reason") for r in results))


if __name__=="__main__":
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode
            and sys.flags.isolated and sys.flags.no_site):
        raise SystemExit("Use Python 3.12 -B -I -S")
    action, = sys.argv[1:]
    assert action in ("test","seal","save","verify")
    checked(HERE.parent/"Plan.md",next(iter(PINS.values())))
    if action=="test":
        selftest()
    elif action=="seal":
        print("Freeze",seal(True))
    else:
        print("Freeze",seal(False))
        selftest()
        run(action=="save")
