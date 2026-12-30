"""Read-only archival venue diagnostic. Output is confined to the local study."""
import csv
from collections import Counter
from datetime import datetime, UTC
from decimal import Decimal as D
from hashlib import sha256
import json
from math import floor, isfinite
import os
from pathlib import Path
from struct import Struct
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
ROOM=LAB/"teams/price_room"
MICRO=1000000
TICKET=620000
START=8000000
HOUR=3600
LAMPORTS=(5000,21000,50000)
SYMBOLS=tuple(coin+"USDT" for coin in ("BNB","BTC","ETH","SOL","TAO","XRP","ZEC"))
PHASES=("validation","later")
OUTPUTS={"Freeze.json","Evidence.json"}


def offline(event,args):
    if event.startswith(("socket.","subprocess.","os.system","os.spawn","os.remove","os.rename","os.mkdir")):
        raise PermissionError("offline, local and non-destructive")
    if event=="open" and args[2] & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND):
        path=Path(args[0]).resolve()
        if path.parent!=HERE or path.name not in OUTPUTS or not args[2]&os.O_EXCL:
            raise PermissionError("study output only")


def digest(p):
    assert p.resolve()==p and p.is_relative_to(LAB)
    return sha256(p.read_bytes()).hexdigest()


def read(p):
    return json.loads(p.read_bytes())


def save(name,obj):
    p=HERE/name
    assert name in OUTPUTS and p.resolve()==p
    raw=(json.dumps(obj,indent=2,sort_keys=True,allow_nan=False)+"\n").encode("ascii")
    if not p.exists():
        with p.open("xb") as out:
            out.write(raw)
    assert p.read_bytes()==raw,"immutable evidence differs"
    return digest(p)


def manifest():
    paths=[
        "Study.md","protocol.json","engine/sim.py","run01/receipt.json","run01/arm-11.json",
        "inputs/majors.bin","inputs/majors.json","field/README.md","field/Design.json","field/Field.md",
        "field/0.json","field/1.json","field/sample.py","field/comparison-6.json","three_places/Reference.json",
        "three_places/Source.json","three_places/README.md","fee_model/README.md","pool_charges/README.md",
        "teams/rebate_transfer/README.md","teams/rebate_transfer/critic/Review.md","teams/venue_fit/README.md",
        "teams/onchain/quotes/README.md","teams/beebots/README.md","teams/jev_positive/README.md",
        "teams/vibe_trading/README.md","teams/evidence_examples/README.md","teams/affordable_path/Plan.md",
        "teams/affordable_path/route_check.py"]
    paths.extend("teams/price_room/"+name for name in ("Plan.md","Schema.md","Freeze.json","Receipt.json",
                                                     "Grid.csv","Sales.csv","Coverage.json","Joint.json"))
    return {name:digest(LAB/name) for name in paths}


def check_sources(pins):
    room=read(ROOM/"Receipt.json")
    frozen=read(ROOM/"Freeze.json")
    assert room["freeze"]==pins["teams/price_room/Freeze.json"]
    for file,expected in (frozen["design"]|room["sha256"]).items():
        if "teams/price_room/"+file in pins:
            assert pins["teams/price_room/"+file]==expected
    for file in ("protocol.json","run01/arm-11.json","Study.md","engine/sim.py","inputs/majors.bin","inputs/majors.json"):
        assert frozen["lab"][file]==pins[file]
    protocol=read(LAB/"protocol.json")["data"]
    assert protocol["start"]==START and protocol["arms"][10]=="Adaptive mix" and protocol["hours"][10]==24
    assert protocol["scenarios"]==[["standard",20,3100],["stress",50,6200],["lower",10,310]]
    assert pins["inputs/majors.bin"]==protocol["sources"]["majors"]["bin"]
    assert pins["inputs/majors.json"]==protocol["sources"]["majors"]["json"]
    original=read(LAB/"run01/receipt.json")
    assert original["plan"]==pins["protocol.json"]
    assert [x["sha"] for x in original["records"] if x["worker"]==11]==[pins["run01/arm-11.json"]]
    spec=read(LAB/"field/Design.json")["terms"]
    assert spec["parent"]==pins["protocol.json"]
    assert spec["code"]["sample.py"]==pins["field/sample.py"] and spec["code"]["Field.md"]==pins["field/Field.md"]
    field=read(LAB/"field/comparison-6.json")
    assert field["study"]==pins["field/Design.json"] and field["orders"]==0
    for i in ("0","1"):
        assert field["raw"][i]==pins["field/"+i+".json"]
    assert read(LAB/"three_places/Source.json")["sources"]["Reference.json"]==pins["three_places/Reference.json"]


def micros(x):
    y=D(x)*MICRO
    assert y==int(y)
    return int(y)


def utc(t,fmt="%Y-%m-%d %H:%M:%S"):
    return datetime.fromtimestamp(t,UTC).strftime(fmt)


def clipped_price(p):
    return f"{p:.9f}"


def below(mark,minimum):
    return None if minimum is None or mark is None else mark<minimum


def network_fits(price,lamports):
    return None if price is None else (price*lamports<=310000)


def gross(ratio,rate):
    return floor(TICKET*((10000-rate)/10000)**2*ratio)


def recalc_exit(bar,start):
    initial=bar(start)
    if initial is None:
        return "absent_entry",start,None
    basis=initial[0]
    for offset in range(25):
        t=start+offset*HOUR
        row=bar(t)
        if row is None:
            return "unresolved",t,None
        if offset==24:
            return "time",t,row[0]/basis
        if row[1]<=.85*basis:
            return "stop",t,min(.85,row[0]/basis)
    raise AssertionError("missing exit")


def synthetic():
    def fixture(changes):
        return recalc_exit(lambda t:changes.get(t//HOUR,(100,99)),0)
    cases={
        "first_stop":fixture({0:(100,85),1:(30,30)})==("stop",0,.85),
        "worse_open":fixture({1:(80,76)})==("stop",HOUR,.8),
        "deadline_open":fixture({24:(99,30)})==("time",24*HOUR,.99),
        "missing_entry":fixture({0:None})[0]=="absent_entry",
        "missing_exit":fixture({24:None})[0]=="unresolved",
        "missing_held":fixture({12:None})[0]=="unresolved",
        "equal_floor":below(D(".62"),D(".62")) is False,
        "missing_rule":below(D(".62"),None) is None,
        "smaller_exit":below(D(".62")*D(".999")*D(".85"),D(".62")),
        "fixed_equal":network_fits(D(62),5000),
        "fixed_exceeded":not network_fits(D("62.00001"),5000),
        "fixed_unknown":network_fits(None,21000) is None,
        "flat_cost":gross(1.,10)-620-TICKET==-1860}
    assert all(cases.values()),[name for name,ok in cases.items() if not ok]
    return sorted(cases)


def field_refs(pins):
    windows=read(LAB/"field/Design.json")["terms"]["windows"]
    references=[]
    for i in ("0","1"):
        data=read(LAB/("field/"+i+".json"))
        lo,hi=windows[i]
        assert data["stage"]==i and not data["halt"] and data["plan"]==pins["field/Design.json"]
        assert [x["method"] for x in data["attempts"]]==["exchangeInfo","ticker/24hr"]
        assert all(x["status"]==200 and lo<=x["at"]<=x["end"]<hi for x in data["attempts"])
        assert lo<=data["receipt"]<=data["done"]<hi
        view={}
        for symbol in SYMBOLS:
            minimum=data["min"].get(symbol)
            item=dict(minimum=micros(minimum) if minimum else None,spread=None)
            if symbol in data["ticks"]:
                t,bid,ask,bid_size,ask_size=data["ticks"][symbol]
                assert -1<=data["receipt"]-t/1000<=90
                b,a,bq,aq=map(D,(bid,ask,bid_size,ask_size))
                assert 0<b<a and bq>0 and aq>0
                mid=(a+b)/2
                item["spread"]=dict(full_bp=f"{(a-b)/mid*10000:.6f}",buy_vs_mid_bp=f"{(1-mid/a)*10000:.6f}",
                                    sell_vs_mid_bp=f"{(1-b/mid)*10000:.6f}",display_covers_ticket=min(a*aq,b*bq)>=D(".62"))
            view[symbol]=item
        references.append(dict(date_utc=utc(data["attempts"][0]["end"]),items=view))
    detail={}
    for row in read(LAB/"three_places/Reference.json")["market"]:
        symbol=row["symbol"]
        if symbol in SYMBOLS:
            assert symbol not in detail and row["status"]=="TRADING" and row["permitted"]
            rule,=row["notional"]
            size,=row["size"]
            assert rule["filterType"]=="NOTIONAL" and size["filterType"]=="LOT_SIZE"
            detail[symbol]=dict(date_utc=row["asof"],minimum=micros(rule["minNotional"]),market=rule["applyMinToMarket"],
                                average_minutes=rule["avgPriceMins"],step=size["stepSize"],minimum_quantity=size["minQty"])
    return references,detail


def tape():
    meta=read(LAB/"inputs/majors.json")
    raw=(LAB/"inputs/majors.bin").read_bytes()
    assert sha256(raw).hexdigest()==meta["sha"] and tuple(meta["symbols"])==SYMBOLS
    packet=Struct("<7d")
    assert len(raw)==packet.size*len(SYMBOLS)*meta["hours"]
    def bar(symbol,t):
        h,rem=divmod(t-meta["start"],HOUR)
        assert not rem and 0<=h<meta["hours"]
        k=SYMBOLS.index(symbol)*meta["hours"]+h
        values=packet.unpack_from(raw,k*packet.size)
        if not any(values):
            return None
        o,hi,lo,c,*_=values
        assert all(map(isfinite,values)) and 0<lo<=min(o,c)<=max(o,c)<=hi
        return o,lo
    return bar


def collect(phase,bar,refs,detail):
    key="majors|11|"+phase
    cover=read(ROOM/"Coverage.json")[key]
    assert cover["rule"]=="Adaptive mix" and cover["source_status"]=="COMPLETE" and cover["status"]=="ELIGIBLE"
    assert cover["closed"]==cover["scheduled"]==124 and not cover["unresolved"] and not cover["canceled"] and not cover["gaps"]
    book=read(LAB/"run01/arm-11.json")["books"]["majors"]
    assert book["label"]==cover["rule"] and book["duration"]==24
    original={a["scenario"]:a for a in book["outcomes"] if a["phase"]==phase}
    cases={"lower":(10,310),"standard":(20,3100)}
    with (ROOM/"Grid.csv").open("r",newline="",encoding="ascii") as src:
        grid={(int(x["bp"]),int(x["f"])):x for x in csv.DictReader(src) if x["key"]==key}
    with (ROOM/"Sales.csv").open("r",newline="",encoding="ascii") as src:
        trades=[r for r in csv.DictReader(src) if r["key"]==key]
    assert len(trades)==124 and len(grid)==16
    for name,(b,f) in cases.items():
        op=original[name]
        assert (op["bps"],op["fee"],op["n"],op["unresolved"])==(b,f,len(trades),None)
        assert len(op["trades"])==len(trades) and op["audit"].get("too_small",0)==0
        assert op["audit"].get("no_entry",0)==op["audit"].get("unpriced",0)==0
    by_asset={s:Counter() for s in SYMBOLS}
    by_month=Counter()
    results={name:[] for name in cases}
    cash={name:START for name in cases}
    date_checks=Counter()
    fees={str(l):Counter() for l in LAMPORTS}
    shared={"entry":[],"sale":[]}
    earlier=cover["start"]-1
    proxy=[]
    ideal=[]
    for j,r in enumerate(trades):
        symbol=r["symbol"]
        count=by_asset[symbol]
        count["starts"]+=1
        count[r["reason"]]+=1
        d,e,t=map(int,(r["decision"],r["entry"],r["sale"]))
        assert earlier<d<e<=t<cover["end_exclusive"] and e==d+HOUR and int(r["principal"])==TICKET
        earlier=t
        why,exit_time,ratio=recalc_exit(lambda instant:bar(symbol,instant),e)
        assert (why,exit_time,ratio)==(r["reason"],t,float.fromhex(r["ratio_hex"]))
        price=bar(symbol,e)[0]
        assert price==float.fromhex(r["entry_hex"])
        assert bar(symbol,t)==(float.fromhex(r["sale_open_hex"]),float.fromhex(r["sale_low_hex"]))
        for name,(rate,fixed) in cases.items():
            assert TICKET+2*fixed<=min(820000,cash[name]//10)
            before_fixed=gross(ratio,rate)-TICKET
            assert before_fixed==int(r["base_"+str(rate)])
            net=before_fixed-2*fixed
            cash[name]+=net
            results[name].append(net)
            assert original[name]["trades"][j]==[d,symbol,e,t,why,TICKET,round(ratio,12),net,cash[name]]
        pnl=results["lower"][-1]
        by_month[utc(t,"%Y-%m")]+=pnl
        count["lower_net"]+=pnl
        count["wins"]+=int(pnl>0)
        count["losses"]+=int(pnl<0)
        count["flat"]+=int(pnl==0)
        sale_value=D(".61938")*D(str(ratio))
        ideal_value=D(".62")*D(str(ratio))
        proxy.append(sale_value)
        ideal.append(ideal_value)
        assert int(r["base_0"])==gross(ratio,0)-TICKET
        for i,source in enumerate(refs):
            minimum=source["items"][symbol]["minimum"]
            for direction,v in (("entry",D(".62")),("sale",sale_value),("no_fee_sale",ideal_value)):
                blocked=below(v*MICRO,minimum)
                status="unknown" if blocked is None else "below" if blocked else "not_below"
                date_checks[f"start_{i}_{direction}_{status}"]+=1
        if symbol in detail:
            extra=detail[symbol]
            count["full_filter_count"]+=1
            count["under_full_entry"]+=int(TICKET<extra["minimum"])
            count["under_full_sale"]+=int(sale_value*MICRO<extra["minimum"])
            cost_per_unit=D(str(price))
            quantum=D(extra["step"])*cost_per_unit
            count["exact_model_lot_step"]+=int(D(".61938")%quantum==0)
            count["below_minimum_quantity"]+=int(D(".61938")<cost_per_unit*D(extra["minimum_quantity"]))
        for leg,instant in (("entry",e),("sale",t)):
            sol=bar("SOLUSDT",instant)
            mark=None if sol is None else D(str(sol[0]))
            if mark is not None:
                shared[leg].append(mark)
            for lamports in LAMPORTS:
                fits=network_fits(mark,lamports)
                fees[str(lamports)][leg+("_unknown" if fits is None else "_fits" if fits else "_over")]+=1
    assert sum(v["stop"] for v in by_asset.values())==cover["stops"]
    assert sum(v["time"] for v in by_asset.values())==cover["timed"]
    before=sum(int(r["base_0"]) for r in trades)
    assert before==int(grid[(0,0)]["net"]) and before+START==int(grid[(0,0)]["funded_cash"])
    summary={}
    for name,(b,f) in cases.items():
        op=original[name]
        g=grid[(b,f)]
        changes=results[name]
        net=sum(changes)
        passive=gross(bar("SOLUSDT",cover["end_exclusive"]-HOUR)[0]/bar("SOLUSDT",cover["start"]+HOUR)[0],b)-TICKET-2*f
        assert op["net"]==net==int(g["net"]) and cash[name]==int(g["funded_cash"]) and not g["first_block"]
        assert op["hold_sol"]==passive==int(g["sol"])
        assert op["without_best"]==net-max(changes)==int(g["trim_net"])
        check=dict(net=net,funded_cash=cash[name],sol=passive,best=max(changes),trim_net=net-max(changes),
                   fixed_total=2*f*len(trades),proportional_total=before-net-2*f*len(trades),
                   debits=len(trades)*(TICKET+f),credits=len(trades)*(TICKET+f)+net,
                   wins=sum(x>0 for x in changes),losses=sum(x<0 for x in changes),flat=changes.count(0))
        assert all(int(g[k])==v for k,v in check.items())
        summary[name]=check
    assert sum(by_month.values())==sum(v["lower_net"] for v in by_asset.values())==summary["lower"]["net"]
    assert sum(v["starts"] for v in by_asset.values())==len(trades)
    missing={leg:len(trades)-len(prices) for leg,prices in shared.items()}
    ranges={leg:[str(min(values)),str(max(values))] if values else None for leg,values in shared.items()}
    return dict(period=cover["period"],status=cover["source_status"],starts=len(trades),
                attempted_missing=cover["canceled"],unresolved=cover["unresolved"],stops=cover["stops"],
                timed=cover["timed"],assets=by_asset,months=by_month,positive_months=sum(v>0 for v in by_month.values()),
                overlaps_skipped=original["lower"]["audit"]["overlap"],window_end=original["lower"]["audit"].get("window_end",0),
                before_charges=before,cases=summary,range_before_sale_cost=list(map(clipped_price,(min(proxy),max(proxy)))),
                range_with_no_charges=list(map(clipped_price,(min(ideal),max(ideal)))),minimum_comparison=date_checks,
                proxy_fee_counts=fees,proxy_SOL_price=ranges,missing_proxy_marks=missing)


def run(pins):
    check_sources(pins)
    refs,detail=field_refs(pins)
    bar=tape()
    periods={p:collect(p,bar,refs,detail) for p in PHASES}
    all_symbols=sorted({pair for case in periods.values() for pair,a in case["assets"].items() if a["starts"]})
    network={str(l):dict(fixed_at_60=micros(D(l)*60/1000000000),sol_limit=clipped_price(D(310000)/l)) for l in LAMPORTS}
    joint,=[r for r in read(ROOM/"Joint.json") if r["pair"]=="majors|11" and r["bp"]==10]
    return dict(seal=digest(HERE/"Freeze.json"),units="microdollars except quoted decimal dollar ranges and bps",
                pairs=all_symbols,field=refs,full_filters=detail,periods=periods,network_examples=network,
                fixed_room={"unchanged":joint["qualifying_cap"],"omit_one_best_per_period":joint["with_best_test_cap"]})


def main():
    assert sys.version_info[:2]==(3,12) and __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    sys.addaudithook(offline)
    assert sys.argv[1:] in (["freeze"],["calculate"],["check"])
    tests=synthetic()
    mode=sys.argv[1]
    pins=manifest()
    check_sources(pins)
    if mode=="freeze" and not (HERE/"Freeze.json").exists():
        save("Freeze.json",dict(utc=datetime.now(UTC).isoformat(),sha256=pins,fixtures=tests))
    frozen=read(HERE/"Freeze.json")
    assert frozen["sha256"]==pins and frozen["fixtures"]==tests
    print("fixtures",len(tests),"inputs and design",len(pins),"sealed",digest(HERE/"Freeze.json"))
    if mode!="freeze":
        evidence=run(pins)
        if mode=="check":
            assert (HERE/"Evidence.json").exists()
        print("evidence",save("Evidence.json",evidence))


if __name__=="__main__":
    main()
