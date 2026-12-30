"""PIP-163 offline arithmetic reference. Python 3.12 -I -B -S, no strategy imports."""
from collections import Counter, defaultdict
import csv
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D, getcontext
import hashlib
import io
import json
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
ROOT = LAB.parents[1]
assert sys.version_info[:2] == (3, 12) and __debug__
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
getcontext().prec = 45
START, SIZE = 8_000_000, 620_000
COST = {"standard": (20, 3_100), "stress": (50, 6_200), "gross": (0, 0)}
sources = {}
traces = io.StringIO(newline="")
series = csv.writer(traces, lineterminator="\n")
series.writerow(("study", "period", "scenario", "utc", "point", "closed_balance_usd", "mark_usd"))


def usd(micro):
    return "" if micro is None else f"{D(micro) / 1_000_000:.6f}"


def file(path):
    p = LAB / path
    data = p.read_bytes()
    sources[path] = hashlib.sha256(data).hexdigest()
    return data


def rows(path):
    return list(csv.DictReader(io.StringIO(file(path).decode("utf-8-sig"))))


def doc(path):
    return json.loads(file(path))


def equal(observed, expected, tag):
    if observed != expected:
        raise AssertionError((tag, observed, expected))


def fields(observed, expected, tag):
    equal({k: observed[k] for k in expected}, expected, tag)


def pnl(ratio, kind):
    bp, charge = COST[kind]
    return int(SIZE * ratio * (10_000 - bp)**2 / 100_000_000) - SIZE - 2 * charge


def stamp(t):
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%MZ")


def tally(raw, net, kind):
    assert len(raw) == len(net)
    gross, change, fixed = sum(raw), sum(net), len(raw) * 2 * COST[kind][1]
    return dict(sales=len(raw), gross_wins=sum(x > 0 for x in raw), wins=sum(x > 0 for x in net),
                gross=gross, fixed=fixed, other_cost=gross-change-fixed, cost=gross-change,
                net=change, without_best=change-max(0, *net), last_settled=START+change)


def crossover():
    prefix = "teams/vibe_cross/"
    quotes = rows(prefix+"Prices.csv")
    daily = rows(prefix+"Daily.csv")
    summaries = doc(prefix+"Summary.json")["windows"]
    closes = [D(q["close"]) for q in quotes]
    gap = {i: sum(closes[i-20:i])/20 - sum(closes[i-50:i])/50 for i in range(50, len(quotes))}
    after = lambda i: datetime.fromisoformat(quotes[i]["date"])
    assert all(after(i)-after(i-1) == timedelta(days=1) for i in range(1, len(quotes)))
    answer = {}
    unique = set()
    for s in summaries:
        year, rule, kind = str(s["year"]), s["rule"], s["case"]
        key = (year, rule, kind)
        inputs = [i for i,q in enumerate(quotes) if q["date"].startswith(year)]
        reference = [d for d in daily if (d["year"], d["rule"], d["case"]) == key]
        assert len(inputs) == len(reference) == s["days"]
        hold = rule == "hold"
        stake = None
        cash = peak = START
        dd = D(0)
        raw, net = [], []
        for i,d in zip(inputs, reference):
            q = quotes[i]
            day, o, low, close = q["date"], D(q["open"]), D(q["low"]), D(q["close"])
            signal = "flat"
            if not hold:
                if gap[i] > 0 >= gap[i-1]:
                    signal = "up"
                if gap[i] < 0 <= gap[i-1]:
                    signal = "down"
            buy = stake is None and (signal == "up" or (hold and i == inputs[0]))
            if buy:
                assert SIZE + COST[kind][1]*2 <= cash//10
                stake, opened = o, day
            reason = "none"
            if stake is not None:
                stop = stake * D("0.85")
                if not hold and o <= stop:
                    exit_px, reason = o, "gap" if o < stop else "stop"
                elif signal == "down":
                    exit_px, reason = o, "cross"
                elif not hold and low <= stop:
                    exit_px, reason = stop, "stop"
                elif i == inputs[-1]:
                    exit_px, reason = close, "end"
                if reason != "none":
                    if not hold:
                        unique.add((opened, day))
                    net.append(pnl(exit_px / stake, kind))
                    raw.append(pnl(exit_px / stake, "gross"))
                    cash += net[-1]
                    stake = None
            mark = cash if stake is None else cash + pnl(close/stake, kind)
            peak = max(peak, mark)
            dd = min(dd, D(100) * (mark-peak)/peak)
            fields(d, dict(date=day, signal=signal, entry=str(int(buy)), exit=reason,
                           equity=str(mark), settled=str(cash)), key)
            series.writerow(("BTC", year, rule+"_"+kind, day, "daily_close", usd(cash), usd(mark)))
        assert stake is None
        x = tally(raw, net, kind)
        x.update(first=reference[0]["date"], last=day, days=len(inputs),
                 max_drawdown_pct=round(float(dd), 8))
        fields(s, dict(closed=x["sales"], ending=cash, net=x["net"], gross=x["gross"],
                       wins=x["wins"], cost=x["cost"], net_without_best=x["without_best"]), key)
        equal(s["max_drawdown"]["signed_percent"], x["max_drawdown_pct"], key)
        answer.setdefault(year, {})[rule+"_"+kind] = x
    assert len(unique) == 12 and len(daily) == 4260
    return answer


def breezy():
    prefix = "teams/breezy_check/"
    calendar = rows(prefix+"Calendar.csv")
    sales = rows(prefix+"Sales.csv")
    paths = doc(prefix+"Results.json")["paths"]
    meta, data = doc("inputs/majors.json"), file("inputs/majors.bin")
    equal(sources["inputs/majors.bin"], meta["sha"], "hourly bars")
    def quote(sym, when, col=0):
        step, offset = divmod(when-meta["start"], 3600)
        assert offset == 0 and 0 <= step < meta["hours"]
        slot = meta["symbols"].index(sym+"USDT")*meta["hours"] + step
        value = D(str(struct.unpack_from("<d", data, (7*slot+col)*8)[0]))
        assert value > 0
        return value
    choices = {}
    scores = {}
    for a in calendar:
        t, sym = int(a["decision"]), a["symbol"]
        if a["selected"] == "1":
            assert t not in choices and a["qualified"] == "1"
            choices[t] = sym
        if a["score"]:
            scores[t,sym] = int(a["score"])
    out = {}
    unique = set()
    for p in paths:
        window, kind = p["window"], p["case"]
        candidates = [x for x in sales if (x["window"],x["case"]) == (window,kind)]
        lo, hi = p["left_utc"], p["end_exclusive_utc"]
        fee = COST[kind][1]
        gross, net = [], []
        position = None
        cash = peak = START
        draw = 0
        series.writerow(("Breezy",window,kind,stamp(lo),"start",usd(START),""))
        for t in range(lo, hi, 14400):
            if position is None and t in choices:
                assert SIZE+2*fee <= cash//10
                position = choices[t], t+3600
            elif position and scores[t,position[0]] <= 0:
                sym, entry = position
                sale = t+3600
                price = quote(sym,entry)
                assert all(quote(sym,h,2) > D("0.85")*price for h in range(entry,sale,3600))
                ratio = quote(sym,sale)/price
                reward, raw = pnl(ratio,kind), pnl(ratio,"gross")
                cash += reward
                peak = max(peak,cash)
                draw = max(draw,peak-cash)
                expected = dict(symbol=sym, decision=entry-3600, entry=entry, sale=sale, reason="trend",
                                stake=SIZE,buy_debit=SIZE+fee,sale_credit=SIZE+fee+reward,
                                gross_pnl=raw,net_pnl=reward,cash=cash)
                fields(candidates[len(net)], {k:str(v) for k,v in expected.items()}, (window,kind,t))
                gross.append(raw)
                net.append(reward)
                unique.add((entry,sale,sym))
                series.writerow(("Breezy",window,kind,stamp(sale),"sale",usd(cash),""))
                position = None
        assert position is None and len(candidates) == len(net)
        x = tally(gross,net,kind)
        first = candidates[0]
        buys = {sym:(sym,lo+3600) for sym in ("BTC","ETH","SOL")}
        buys["first"] = first["symbol"],int(first["entry"])
        x.update(draw=draw,controls={k:pnl(quote(sym,hi-3600)/quote(sym,t),kind)
                                      for k,(sym,t) in buys.items()})
        fields(p,{k:v for k,v in x.items() if k not in ("last_settled","cost")},(window,kind))
        x.update(first=stamp(lo), end_exclusive=stamp(hi),
                 counts=dict(Counter(a["symbol"] for a in candidates)))
        out.setdefault(window,{})[kind] = x
    assert len(unique)==83 and len(sales)==332 and len(choices)==1725
    end = count = 0
    for entry,sale,_ in sorted(unique,key=lambda trade: trade[1]):
        if entry-1201*3600 > end:
            count += 1
            end = sale
    equal(count,12,"disjoint periods")
    out["counts"] = dict(ledger_rows=len(sales), distinct_sales=len(unique),
                         decision_times=len({a["decision"] for a in calendar}), qualifying=len(choices),
                         qualifying_while_busy=len(choices)-len(unique), max_disjoint=count)
    return out


def returns_for_choices(schedule):
    reader = ROOT/"tmp/jev-public-reader-145"
    library = reader/"_duckdb.pyd"
    assert library.resolve() == library
    equal(hashlib.sha256(library.read_bytes()).hexdigest(),
          "6914897aae46f23f1840ba5e42416ffb2f5458890299a0da7bf88d5ad20801d8","pinned local DuckDB")
    sys.path.insert(0,str(reader))
    import _duckdb
    sys.path.pop(0)
    assert _duckdb.__version__ == "2.0.1"
    parquet = "jev_replay/public/intraday_outcomes.parquet"
    file(parquet)
    equal(sources[parquet],"79d6fe0654b889da453d32ba8429b2edba0441933ebb0cba8fabd36d4ca3229a","outcome table")
    book = defaultdict(dict)
    with _duckdb.connect(":memory:",config={"threads":"1","autoinstall_known_extensions":"false",
            "autoload_known_extensions":"false","allow_unsigned_extensions":"false",
            "memory_limit":"240MB"}) as db:
        sql = """SELECT epoch(ts)::BIGINT, symbol, ret_15m_bp FROM read_parquet(?)
                 WHERE epoch(ts)::BIGINT IN (SELECT unnest(?))"""
        records = db.execute(sql,[str(LAB/parquet),[a["t"] for a in schedule]]).fetchall()
        for t,name,bp in records:
            assert name not in book[t]
            book[t][name] = None if bp is None else (D.from_float(bp)/10_000).exp()
    assert len(book) == 912 and all(len(x)==6 for x in book.values())
    return book


def jev():
    periods = doc("jev_replay/Calendar.json")["periods"]
    saved = doc("jev_replay/Recorded.json")
    results = doc("jev_replay/Results.json")["periods"]
    ceilings = doc("fair_draw/Results.json")["cases"]
    schedule = [a for p in periods for a in p["schedule"]]
    assert len({a["t"]//86400 for a in schedule}) == len(schedule) == 912
    assert all(0 < y["t"]-x["t"] < 172800 for x,y in zip(schedule,schedule[1:]))
    book = returns_for_choices(schedule)
    out = {}
    for i,p in enumerate(periods):
        name = p["half"]
        picks = p["schedule"]
        assert len(picks) == 456
        out[name] = {"choices":len(picks), "first":stamp(picks[0]["t"]), "last":stamp(picks[-1]["t"])}
        missing = [[stamp(a["t"])[:10],a["s"]] for a in picks if book[a["t"]][a["s"]] is None]
        equal(missing,results[i]["missing_scheduled"], name+" missing prices")
        out[name]["unpriced_choices"] = missing
        for kind,(_,fee) in COST.items():
            status, stop, cash = "reached_end", None, START
            net, raw, peers = [], [], []
            recorded = saved[i][kind]
            for a in picks:
                t,sym = a["t"],a["s"]
                line = book[t]
                if cash//10 < SIZE+2*fee:
                    status,stop = "size_limit",stamp(t)
                    series.writerow(("Jev",name,kind,stop,"size_limit",usd(cash),""))
                    break
                if line[sym] is None:
                    status,stop = "unknown",stamp(t)
                    series.writerow(("Jev",name,kind,stop,"unknown_price","",""))
                    break
                change = pnl(line[sym],kind)
                peer = None if None in line.values() else sum(pnl(v,kind) for k,v in line.items() if k != sym)
                before = cash
                cash += change
                fields(recorded[len(net)],dict(t=t,symbol=sym,net=change,raw=pnl(line[sym],"gross"),
                     before=before,after=cash,peers_x5=peer,fixed=2*fee),(name,kind,t))
                peers.append(peer)
                net.append(change)
                raw.append(pnl(line[sym],"gross"))
                series.writerow(("Jev",name,kind,stamp(t),"sale_by_decision_clock",usd(cash),""))
            assert len(net) == len(recorded)
            x = tally(raw,net,kind)
            x.update(status=status, first_blocked_utc=stop, end_cash=None if status=="unknown" else cash,
                     peer_delta_by_five=None if None in peers else 5*sum(net)-sum(peers),
                     minimum_equity=(SIZE+2*fee)*10, first_91_net=sum(net[:91]),
                     first_100_net=sum(net[:100]) if len(net)>=100 else None)
            r = results[i]["accounts"][kind]
            fields(r,dict(status=status,end_cash=x["end_cash"],blocked_on=stop[:10] if stop else None),kind)
            fields(r["summary"],dict(net=sum(net),sales=len(net),gross=sum(raw),net_wins=x["wins"],
                   fixed=x["fixed"],rate_and_rounding=x["other_cost"],peer_delta_by_five=x["peer_delta_by_five"]),kind)
            if kind in ("standard","gross"):
                all_six = [[pnl(v,kind) for v in book[a["t"]].values()] for a in picks[:100]]
                bounds = dict(maximum=sum(map(max,all_six)), minimum=sum(map(min,all_six)),
                              mean_x6=sum(map(sum,all_six)), pick=sum(net[:100]))
                fields(ceilings[i]["tests"][kind],bounds,name+" first 100")
                x["first_100_six_choices"] = bounds
            out[name][kind] = x
    return out


def beebots():
    prefix = "teams/beebots/"
    table, report = rows(prefix+"beebots-30-days-hourly.csv"), doc(prefix+"Comparison.json")
    cents = lambda a: int(D(a)*100)
    marks = [(a["hour_utc"],cents(a["total_usd"])) for a in table]
    diffs = Counter(cents(a["total_usd"]) - sum(cents(a[k+"_usd"]) for k in ("breezy","bizzy","boozy")) for a in table)
    equal({str(k):v for k,v in diffs.items()},report["hourly"]["totalMinusComponentSumCents"],"cent rounding")
    dt = datetime.fromisoformat
    gaps = []
    adjacent = 0
    peak = 0
    dd = D(0)
    for i,(t,price) in enumerate(marks):
        peak = max(price,peak)
        dd = min(dd, D(100)*(price-peak)/peak)
        if i:
            then,prev = marks[i-1]
            elapsed,remainder = divmod(dt(t)-dt(then),timedelta(hours=1))
            assert elapsed > 0 and not remainder
            if elapsed>1:
                gaps.append({"from":dict(hour=then,totalCents=prev),"to":dict(hour=t,totalCents=price),
                             "elapsedHours":elapsed,"missing":elapsed-1,"changeCents":price-prev})
                for h in range(1,elapsed):
                    absent = (dt(then)+timedelta(hours=h)).strftime("%Y-%m-%dT%H:%MZ")
                    series.writerow(("BeeBots","30 days","hourly",absent,"missing","",""))
            else:
                adjacent += price-prev
        series.writerow(("BeeBots","30 days","hourly",t,"observed","",f"{D(price)/100:.2f}"))
    first,last = marks[0],marks[-1]
    expected = 1+(dt(last[0])-dt(first[0]))//timedelta(hours=1)
    x = dict(first=first[0],last=last[0],observed=len(marks),expected=expected,missing=expected-len(marks),
             gaps=gaps,oneHourPairs=len(marks)-1-len(gaps),oneHourChange=adjacent,
             gapChange=sum(g["changeCents"] for g in gaps))
    fields(report["hourly"],x,"BeeBots coverage")
    equal(report["hourly"]["observedDrawdown"]["pct"],round(float(dd),6),"observed drawdown")
    assert x["gapChange"] + adjacent == last[1]-first[1]
    nominal, account, model = 99_900,78_516,4_235
    fields(report["reported"],dict(readmeLossCents=nominal-account,
        includingAiLossCents=nominal-account+model,equivalentAfterAiCents=account-model),"published arithmetic")
    x.update(first_mark=first[1],last_mark=last[1],observed_change=last[1]-first[1],
             observed_drawdown_pct=round(float(dd),6), nominal=nominal,reported_account=account,
             reported_ai_cost=model, equivalent_after_ai=account-model,
             economic_loss=nominal-account+model, economic_loss_pct=round((nominal-account+model)*100/nominal,6),
             last_288h_change=last[1]-dict(marks)["2026-10-13T17:00Z"])
    return x


def preserve(path,data):
    target = HERE / path
    if "--write" in sys.argv and not target.exists():
        with target.open("xb") as f:
            f.write(data)
    equal(hashlib.sha256(target.read_bytes()).hexdigest(),hashlib.sha256(data).hexdigest(),path)


def main():
    assert sys.argv[1:] in ([],["--write"])
    reference = dict(study="PIP-163", units="millionths of USD except BeeBots cents, counts and percentages",
                     initial=START,size=SIZE, per_leg_bp_and_fixed=COST, BTC=crossover(), Breezy=breezy(),
                     Jev=jev(), BeeBots=beebots())
    data = traces.getvalue().encode()
    reference["source_sha256"] = sources
    reference["series_sha256"] = hashlib.sha256(data).hexdigest()
    reference["script_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    preserve("Series.csv",data)
    preserve("Truth.json",(json.dumps(reference,indent=2,sort_keys=True,allow_nan=False)+"\n").encode())
    print(f"PASS. {len(sources)} inputs. {len(data.splitlines())-1} labeled records. UTC.")


if __name__ == "__main__":
    main()
