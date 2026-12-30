"""Exact cap attribution and timing audit using the prior frozen directory only."""
from calendar import monthrange
from collections import Counter
import csv
from datetime import date, timedelta
from fractions import Fraction as F
from hashlib import sha256
import io
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ORIGINAL = HERE.parents[1]
DATA = HERE.parents[3]/"three_places"
DAY = timedelta(days=1)
SCHEDULE = "2336afac96758c0294fdd8da2f86c5cfd66f904bbbfbd1344442985c99136664"
SOURCE = "ec0613849d7e144feb07d2ba2b755a21f737d2e7e0cc6462ba29ef45f2b6cea8"
PLAN = "2952fbc4453559db71d105c9d10faa68bab5207afe6e02810f3a46be82caea80"
PRIOR = "db370e3aca09244930ee95b479200c672df440eedc2bd28b6eefbe80e0a180af"
SETTLED = "988506593e0e9035ea928bb848fe13c9fc6ce45489bdf46e15f854a813c117e6"
SIZING = "5917b82faa65eb7af8789bcdf62c2c0f4370a40a69f246a1ed7d5f92638f3152"
PRIMARY = "23c834b9f6a040a199dd1addc348299d2d1337a811f9350dd97e5376f9da6f25"
UNIVERSE = "ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP".split()


def _pinned(path, digest):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError("input changed "+path.name)
    return raw.decode("utf-8")


def _load():
    manifest = json.loads(_pinned(DATA/"Source.json",SOURCE))
    def source(name):
        return _pinned(DATA/name,manifest["sources"][name])
    bars, limits = {}, {}
    for symbol in UNIVERSE:
        ref = csv.DictReader(io.StringIO(source(f"support/{symbol}.csv")))
        prices = csv.DictReader(io.StringIO(source(f"prices/{symbol}.csv")))
        book = {}
        for i,r,v in zip(range(2587),prices,ref,strict=True):
            d = date(2019,11,1)+i*DAY
            ms = (d-date(1970,1,1)).days*86_400_000
            assert r["date"] == str(d) and int(v["open_ms"]) == ms and int(v["close_ms"]) == ms+86_399_999
            opening,close,volume = F(r["open"]),F(r["close"]),F(v["volume"])
            assert volume > 0 and int(v["trades"]) > 0
            assert 0 < F(r["low"]) <= min(opening,close) <= max(opening,close) <= F(r["high"])
            book[d] = opening,close,volume
        bars[symbol] = book
    for r in json.loads(source("Reference.json"))["market"]:
        q, = r["size"]
        floor, = r["notional"]
        limits[r["symbol"].removesuffix("USDT")] = tuple(map(F,(
            q["stepSize"],q["minQty"],q["maxQty"],floor["minNotional"])))
    assert set(limits) == set(UNIVERSE)
    rows = list(csv.DictReader(io.StringIO(_pinned(ORIGINAL/"Schedule.csv", SCHEDULE))))
    result = []
    for i,r in zip(range(83),rows,strict=True):
        first = date(2020+i//12,i%12+1,1)
        end = first.replace(day=monthrange(first.year,first.month)[1])
        assert (r["signal"],r["entry"],r["exit"]) == (str(first-DAY),str(first+DAY),str(end))
        names = tuple(sorted(r["quiet"].split("+")))
        assert len(set(names)) == len(names) == 3 and set(names) <= bars.keys()
        result.append((first-DAY,first+DAY,end,names))
    return bars,limits,result


def _window(book,signal):
    """End with the signal itself. A 28-return score needs one more opening close."""
    def observations():
        for k in range(27,-1,-1):
            d = signal-k*DAY
            _,close,volume = book[d]
            yield close*volume/100,d
    return min(observations())


def _challenge(book,signal,entry,exit_day):
    cap, day = _window(book,signal)
    # Supply only the 28 allowed dates. Then add tiny values outside that interval.
    left = signal-27*DAY
    window = {left+i*DAY:book[left+i*DAY] for i in range(28)}
    assert _window(window,signal) == (cap,day) and left <= day <= signal == entry-2*DAY
    probe = (F(1),F(1),cap*50)
    for d in (left-DAY,signal+DAY,entry,exit_day-DAY,exit_day):
        assert _window(window | {d:probe},signal) == (cap,day)
    for d in (left,signal):
        assert _window(window | {d:probe},signal) == (cap/2,d)
    return cap,day


def _status(qty,price,volume,rule):
    step, least, most, minimum = rule
    if qty*price < minimum:
        return "notional"
    if not least <= qty <= most or qty%step:
        return "quantity"
    return "volume" if qty*100 > volume else "bought"


def _quantity(cents, price, rate, step):
    all_in = price*(1+rate)
    quantity = F(cents,100)//(all_in*step)*step
    assert 100*quantity*all_in <= cents < 100*(quantity+step)*all_in
    return quantity


def _drop():
    # Hypothetical, wholly separate from the panel. Constant 1 USDT close.
    signal = date(2020,5,31)
    book = {signal-i*DAY:(F(1),F(1),F(1000)) for i in range(28)}
    cap,_ = _window(book,signal)
    assert cap==10
    for rate in (F(2,1000),F(5,1000)):
        q = _quantity(int(cap*100),F(1),rate,F(1))
        terms = (1,1,100,1)
        assert q==9 and _status(q,1,1000,terms)=="bought"
        assert _status(q,1,900,terms)=="bought" and _status(q,1,800,terms)=="volume"
    return dict(cap_usdt=10,units=9,entry_limit=10,later_limit=8,supported_exit=False)


def _rebuild():
    _pinned(HERE.parent/"Plan.md", PLAN)
    bars,limits,dates = _load()
    archive = json.loads(_pinned(ORIGINAL/"Result.json",PRIOR))
    log = csv.DictReader(io.StringIO(_pinned(ORIGINAL/"Settled.csv",SETTLED)))
    old = {(r["span"],r["cost"],r["budget_usd"],r["entry"][:7],r["name"]):F(r["units"])
           for r in log if r["strategy"]=="Quiet"}
    ceilings = {(s,t):_challenge(bars[t],s,b,e) for s,b,e,picks in dates for t in picks}
    records, paths = {}, {}
    for c in archive["cases"]:
        if c["strategy"]!="Quiet":
            continue
        key = c["span"],c["cost"],c["budget_usd"]
        cases = dates if key[0]=="Long" else dates[-35:]
        rate = {"Base":F(2,1000),"Stress":F(5,1000)}[key[1]]
        cash = original_cash = F(key[2])
        bound, changes, prefix, denied = [], [], Counter(), Counter()
        held = []
        for i,(signal,entry,end,names) in enumerate(cases):
            month = str(entry)[:7]
            original_available = i<c["completed_months"] or (
                c["status"]=="withheld" and i==c["completed_months"])
            # All three caps use the same starting cash. The floor of a minimum
            # equals the minimum of the two individual floors.
            plain = cash*10//1
            uncapped = original_cash*10//1
            lots = []
            for t in names:
                slot = key+(month,t)
                book = bars[t]
                step = limits[t][0]
                cap,low_day = ceilings[signal,t]
                cents = min(plain,cap*100//1)
                opening,volume = book[entry][0],book[entry-DAY][2]
                q = _quantity(cents,opening,rate,step)
                ok = _status(q,opening,volume,limits[t])
                records[slot] = (str(signal),plain,cents,q,ok)
                if cents < plain:
                    minimum, maximum = limits[t][1:3]
                    entry_limit = min(maximum,(volume//(100*step))*step)
                    exit_limit = min(maximum,(book[end-DAY][2]//(100*step))*step)
                    bound.append(dict(month=month,name=t,minimum_day=str(low_day),plain_cents=plain,
                                      limited_cents=cents,units=str(q),status=ok,
                                      entry_ceiling=str(entry_limit),exit_ceiling=str(exit_limit)))
                    if t=="DOGE" and month=="2020-06":
                        assert minimum <= q <= exit_limit == 853850
                if ok=="bought":
                    cash -= q*opening*(1+rate)
                    assert cash >= 0
                    lots.append((t,q))
                else:
                    denied[ok] += 1
                if original_available:
                    oq = _quantity(uncapped,opening,rate,step)
                    before = _status(oq,opening,volume,limits[t])
                    prefix[before] += 1
                    if before=="bought" and i<c["completed_months"]:
                        assert old.pop(slot)==oq
                        original_cash += oq*(book[end][1]*(1-rate)-opening*(1+rate))
                    if before!=ok or t=="DOGE" and key[2]=="40000.00" and month in {"2020-01","2020-03","2020-04","2020-06"}:
                        changes.append(dict(month=month,name=t,old_status=before,status=ok,
                                            original_qty=str(oq),new_qty=str(q)))
            for t,q in lots:
                book = bars[t]
                status = _status(q,book[end][1],book[end-DAY][2],limits[t])
                if status!="bought":
                    held.append(dict(exit=str(end),name=t,reason=status))
                    break
                cash += q*book[end][1]*(1-rate)
            if held:
                break
        if not held:
            assert prefix["bought"]==c["completed_sales"]+c["open_positions"]
            assert sum(prefix.values())-prefix["bought"]==c["refused"]
        paths["|".join(key)] = dict(checked=(i+1)*3, common_slots=sum(prefix.values()),
                                     denials=dict(denied), bound=bound, changes=changes, halted=held)
    assert len(paths)==8 and not old
    return records,dict(windows=len(ceilings),perturbations=7*len(ceilings),
                        first_window=[str(dates[0][0]-27*DAY),str(dates[0][0])],
                        last_window=[str(dates[-1][0]-27*DAY),str(dates[-1][0])],
                        verified_slots=len(records),paths=paths,synthetic=_drop())


def run():
    if not __debug__:
        raise RuntimeError("assertions required")
    records,report = _rebuild()
    raw = _pinned(HERE.parent/"Sizing.csv",SIZING)
    for row in csv.DictReader(io.StringIO(raw)):
        key = tuple(row[k] for k in ("span","cost","budget_usd","month","name"))
        assert re.fullmatch(r"[0-9]+\.[0-9]{8}",row["units"])
        actual = row["signal"],int(row["plain_cents"]),int(row["limited_cents"]),F(row["units"]),row["status"]
        assert records.pop(key)==actual, (key,"sizing disagreement")
    assert not records
    cases = json.loads(_pinned(HERE.parent/"Primary.json",PRIMARY))
    matched = set()
    for path in cases:
        label = "|".join(path[f] for f in ("span","cost","budget_usd"))
        assert label not in matched
        matched.add(label)
        evidence = report["paths"][label]
        reductions = evidence["bound"]
        assert path["attempted_slots"]==evidence["checked"] and not evidence["halted"]
        assert path["refusal_reasons"]==evidence["denials"]
        assert path["capped_slots"]==len(reductions)
        assert path["capped_months"]==len({r["month"] for r in reductions})
        assert F(path["ceiling_reduction_usd"])*100==sum(
            r["plain_cents"]-r["limited_cents"] for r in reductions)
    assert matched==report["paths"].keys()
    return dict(**report,sizing_sha256=SIZING,primary_cases=len(matched))


if __name__=="__main__":
    print(json.dumps(run(),sort_keys=True))
