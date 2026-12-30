"""No data input, transport, file writes or clock. Invented assertions only."""
from fractions import Fraction as F
from copy import deepcopy
import ast
from pathlib import Path
import runpy


def _fiction(visit):
    # Independent of collected prices. Use exactly two eligible levels.
    first = visit=="First"
    result = dict(venue="Bitstamp",visit=visit,orders=0,research_only=True,status="complete",rules={},books=[])
    epoch = 1798651140 if first else 1798652100
    result.update(started_ns=epoch*10**9,finished_ns=(epoch+10)*10**9)
    for i, (token,places) in enumerate((("BTC",8),("ETH",6),("SOL",5))):
        symbol = token.lower()+"usd"
        market = token+"-USD"
        source = (epoch + 2*i + 1)*10**6
        seen = source*1000+1_000_000_000
        result["rules"][market] = dict(market_symbol=symbol, base_currency=token,counter_currency="USD",
            name=token+"/USD",market_type="SPOT",matching="Enabled",trading="Enabled",
            instant_and_market_orders="Enabled",minimum_order_value="10.00",base_decimals=places,
            counter_decimals=3 if token=="SOL" else 2)
        point = dict(market=market,bid="1" if first else "100",ask="100" if first else "999",
                     bid_size="1",ask_size="2",source_ms=source//1000,seen_ms=seen//10**6)
        receipt = dict(path="/api/v2/order_book/"+symbol+"/",status=200,start_ns=seen-100_000_000,seen_ns=seen)
        item = dict(market=market,point=point,receipt=receipt,source_us=source,
                    age_ns=1_000_000_000,source_seconds=source//10**6)
        if not first:
            item.update(bids=[["100","1"],["99","1"]], first_excluded_price=None, stop_reason="coverage")
        result["books"].append(item)
    return result


def _bundles(case):
    predict = runpy.run_path(str(Path(__file__).with_name("check.py")))["predict"]
    earlier,later = _fiction("First"),_fiction("Second")
    positive = predict(earlier,later)
    missing = predict(earlier,None)
    for key, row in positive.items():
        cap, pct, fee, market, mode = key
        if cap==8:
            case("pair",row["status"]=="no_entry" and not any(row[k] for k in ("entry_cost","proceeds","pnl")))
            continue
        expected = ("201.20","99.40","197.80","-3.40") if fee==60 else ("202.40","98.80","196.61","-5.79")
        debit,partial,credit,pnl = expected
        case("pair",F(row["quantity"])==2 and row["entry_cost"]==debit and
             (row["status"],F(row["sold"]),F(row["residual"]),row["proceeds"],row["pnl"])==
             (("closed",2,0,credit,pnl) if mode=="depth" else ("partial",1,1,partial,None)))
        case("missing",missing[key]["status"]=="open" and missing[key]["entry_cost"]==debit
             and F(missing[key]["residual"])==2 and missing[key]["proceeds"] is None)
    for change in ("source","receipt","market","identity","bid","duplicate","missing","reordered",
                   "unknown","no_bids","oversized","stopped","age"):
        extra = deepcopy(later)
        item = extra["books"][2]
        if change == "source":
            item["source_us"]-=60_000_001
            item["age_ns"]+=60_000_001_000
            item["source_seconds"]=item["source_us"]//10**6
            item["point"]["source_ms"]=item["source_us"]//1000
        elif change == "receipt":
            item["receipt"]["seen_ns"]-=60_000_000_001
            item["age_ns"]-=60_000_000_001
            item["point"]["seen_ms"]=item["receipt"]["seen_ns"]//10**6
        elif change == "market":
            item["market"]="ETH-USD"
        elif change == "identity":
            item["receipt"]["path"]="/api/v2/order_book/btcusd/"
        elif change == "bid":
            item["point"]["bid"]="99"
        elif change == "duplicate":
            item["bids"][1][0]="100.00"
        elif change == "missing":
            item.pop("source_us")
        elif change == "reordered":
            item["bids"].reverse()
        elif change == "unknown":
            extra["rules"]["SOL-USD"]["matching"]="Unknown"
        elif change == "no_bids":
            item["bids"]=[]
        elif change == "oversized":
            item["bids"] += [["98","1"]]*31
        elif change == "stopped":
            extra["status"]="stopped"
        else:
            item["age_ns"]=15_000_000_001
            item["receipt"]["seen_ns"]=item["source_us"]*1000+item["age_ns"]
            item["point"]["seen_ms"]=item["receipt"]["seen_ns"]//10**6
        out = predict(earlier,extra)
        case("adverse",all(out[k]==missing[k] for k in out if k[3]=="SOL-USD"))
    case("immutable",earlier==_fiction("First") and later==_fiction("Second"))


def _limits(case):
    folder = Path(__file__).resolve().parent
    engine = runpy.run_path(str(folder/"check.py"))
    predict = engine["predict"]
    # Isolate three pure functions only. Never load measurement routines.
    defs = [x for x in ast.parse((folder.parent/"basis.py").read_bytes()).body
            if isinstance(x,ast.FunctionDef) and x.name in {"clip","check_clip","require"}]
    assert len(defs)==3
    scope = dict(F=F,MAX_LEVELS=32,positive=engine["M"]["number"])
    exec(compile(ast.Module(body=defs,type_ignores=[]),"depth controls","exec"),scope)
    first,second = _fiction("First"),_fiction("Second")
    key = (40000,100,60,"SOL-USD","depth")
    def decimal(i):
        return f"{(10000-i)//100}.{(10000-i)%100:02d}"
    capped = [[decimal(i),"0.05"] for i in range(32)]
    target = capped[:-1]+[[decimal(31),"0.45"]]
    for levels,reason,excluded,expected in (
        ([["100","1"]],"provided_end",None,"partial"),
        ([["100","1"]],"impact_limit","98.999","partial"),
        ([["100","1"]],"impact_limit","99","open"),
        ([["100","1"]],"coverage",None,"open"),
        ([["100","1"],["99","1"]],"provided_end",None,"open"),
        ([["100","1"],["99.5","1"],["99","1"]],"coverage",None,"open"),
        (capped,"depth_limit",None,"partial"),(capped,"coverage",None,"open"),
        (target,"coverage",None,"closed"),(target,"depth_limit",None,"open"),
        ([["100","1"],["99.0001","1"]],"coverage",None,"open"),
        ([["100","1"],["99","1.000001"]],"coverage",None,"open"),
    ):
        fake = deepcopy(second)
        item = fake["books"][2]
        item.update(bids=levels,stop_reason=reason,first_excluded_price=excluded)
        item["point"].update(bid=levels[0][0],bid_size=levels[0][1])
        result = predict(first,fake)[key]
        case("truncation", result["status"]==expected)
        try:
            scope["check_clip"](item,dict(step="0.001",largest="2"),fake["rules"]["SOL-USD"])
        except ValueError:
            case("clip_parity",expected=="open")
        else:
            case("clip_parity",expected!="open")
    # Both visits stay inside their collection slots. The observed local gap is 907 s.
    early,late = deepcopy(first),deepcopy(second)
    x,y = early["books"][2],late["books"][2]
    x["receipt"]["start_ns"]+=53*10**9
    x["receipt"]["seen_ns"]+=53*10**9
    early["finished_ns"]=x["receipt"]["seen_ns"]+10**6
    x["point"]["seen_ms"]+=53_000
    x["point"]["source_ms"]+=53_000
    x["source_seconds"]+=53
    x["source_us"]+=53_000_000
    for delta,expected in ((-1,"open"),(0,"closed"),(1,"closed")):
        y["source_us"]=x["source_us"]+900_000_000+delta
        y["source_seconds"]=y["source_us"]//10**6
        y["point"]["source_ms"]=y["source_us"]//1000
        y["age_ns"]=y["receipt"]["seen_ns"]-y["source_us"]*1000
        assert 0<y["age_ns"]<15_000_000_000
        case("clock_case",predict(early,late)[key]["status"]==expected)


def check():
    model = runpy.run_path(str(Path(__file__).with_name("oracle.py")))
    buy,sell = model["buy"],model["sell"]
    weighted,clock = model["weighted_ok"],model["clock_ok"]
    grouped = {}
    def case(group, condition):
        grouped[group] = grouped.get(group,0)+1
        assert condition, (group, grouped[group])

    first = dict(market="SOL-USD",ask="100",ask_size="2",bid="1")
    base = buy(first,40000,100,60)
    stress = buy(first,40000,100,120)
    case("cost", base.units==2000 and base.debit_cents==20120)
    case("cost", stress.units==2000 and stress.debit_cents==20240)
    boundary = [["100","1"],["99","1"]]
    covered, dear = sell(base,boundary),sell(stress,boundary)
    case("cost", covered.credit_cents==19780 and covered.pnl_cents==-340)
    case("cost", dear.credit_cents==19661 and dear.pnl_cents==-579)
    case("cost", buy(dict(first,ask="100.001"),40000,100,60).debit_cents==20121)
    split = sell(base,[["100","0.251"],["99.99","0.250"]])
    case("cost",split.credit_cents == 4979 and split.left==1499 and split.pnl_cents is None)
    case("weight", weighted(F(100),[(F(100),1),(F("98.99"),1)]))
    case("weight", not weighted(F(100),[(F(100),1),(F("98.99"),101)]))
    case("weight", weighted(F(100),[(F(100),1),(F("98.99"),100)]))
    case("weight", not weighted(F(100),[]))
    # The average alone would allow a disallowed level with equal weights.
    breach = sell(base,[["100","1"],["98.99","1"]])
    case("level", breach.units==1000 and breach.left==1000 and breach.levels==(0,))
    case("level", covered.units==2000 and covered.levels==(0,1) and covered.left==0)
    case("level", sell(base,[["100","0.0009"],["98.999","2"]]).units==0)
    case("level", sell(base,[["100","0.0009"],["99","2"]]).levels==(1,))
    case("level", sell(base,[["100","0.09999"],["99","0.00099"]]).units==0)
    case("level", sell(base,[["100","0.1"]]).credit_cents==994)
    case("level", sell(base,[["100","0.099"],["99","0.001"]]).credit_cents==0)
    case("level", sell(base,[["100","0.099"],["99","0.002"]]).units==101)
    case("level", sell(base,[["100","0.10099"],["99","0.10099"]]).units==200)
    case("level", sell(base,[["100","0.1"],["99","8"]]).gross==F("198.1"))
    # A 33rd row must never be the assumed source of the missing amount.
    ladder = [[str(10000-i),"0.05"] for i in range(33)]
    truncated = sell(base,ladder)
    case("depth", truncated.units==1600 and len(truncated.levels)==32 and truncated.left==400)
    case("depth", truncated.pnl_cents is None and truncated==sell(base,ladder[:32]))
    case("depth", sell(base,boundary,top_only=True).units==1000)
    case("depth", sell(base,None).left==2000 and sell(base,None).credit_cents==0)
    for bad in ([["100","1"],["100.00","1"]], [["99","1"],["100","1"]], [],
                [["100","-1"]], [["100",False]], [["NaN","1"]], [["100","0"]]):
        try:
            sell(base,bad)
        except ValueError:
            case("invalid",True)
        else:
            raise AssertionError("invalid level admitted")
    for cap,allocation,expected in ((8,10,26),(8,100,266),(40000,10,133333),(40000,100,1333333)):
        case("sleeve",model["budget_cents"](cap,allocation)==expected)
        for market in model["SCALE"]:
            for fee in (60,120):
                point = dict(first,market=market,ask_size="999")
                entry = buy(point,cap,allocation,fee)
                if cap==8:
                    case("sleeve",entry.units==entry.debit_cents==0)
                else:
                    total = 10_000+fee
                    case("sleeve",entry.units==expected*entry.scale//total and entry.debit_cents<=expected)
    t=1_000_000_000
    for dt_us,first_age,second_age,expect in (
            (900_000_000,0,0,True),(900_000_000,0,15_000_000_000,True),
            (900_000_000,1,0,False),(899_999_999,0,1000,False),
            (900_000_000,0,15_000_000_001,False),(901_000_000,0,-1,False),
            (1_200_000_000,0,0,True),(1_200_000_000,0,1,False),(1_200_000_001,1000,0,False)):
        case("time",clock(t,t*1000+first_age,t+dt_us,(t+dt_us)*1000+second_age)==expect)
    _bundles(case)
    _limits(case)
    return dict(controls=grouped, synthetic=sum(grouped.values()), orders=0, research_only=True)
