"""Pinned archive, exact monthly ranks and supported order counts. No file writes."""
from collections import Counter
import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from fractions import Fraction as F
from hashlib import sha256
import io
import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[3] / "three_places"
TEAM = Path(__file__).resolve().parents[1]
PLAN = "4a6f61d102aadf41a496a45a424dc8f977f34a6e3bb7457553e19bc7d3996023"
SCHEDULE = "2336afac96758c0294fdd8da2f86c5cfd66f904bbbfbd1344442985c99136664"
SOURCE = "ec0613849d7e144feb07d2ba2b755a21f737d2e7e0cc6462ba29ef45f2b6cea8"
NAMES = "ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP".split()
BEGIN, STOP = date(2019,11,1), date(2026,12,1)
EPOCH = date(1970,1,1)
MS = 86_400_000
DAYS = (STOP-BEGIN).days
DAY = timedelta(days=1)


def _pinned(name, digest):
    raw = (ROOT/name).read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError("frozen source changed: "+name)
    return raw.decode("utf-8")


def _positive(raw):
    if not re.fullmatch(r"[0-9]+(?:[.][0-9]{1,8})?", raw) or Decimal(raw) <= 0:
        raise ValueError("invalid numeric observation")
    return Decimal(raw)


def _check_days(price, support):
    p = csv.reader(io.StringIO(price),strict=True)
    s = csv.reader(io.StringIO(support),strict=True)
    assert next(p) == ["date","open","high","low","close"]
    assert next(s) == ["open_ms","volume","close_ms","trades"]
    result = {}
    for i, (d,o,h,l,c), (opening,volume,closing,n) in zip(range(DAYS),p,s,strict=True):
        expected = BEGIN+timedelta(days=i)
        assert d == expected.isoformat()
        ms = (expected-EPOCH).days*MS
        assert opening == str(ms) and closing == str(ms+MS-1)
        assert n.isdecimal() and int(n) > 0
        o,h,l,c = map(_positive,(o,h,l,c))
        assert l <= min(o,c) <= max(o,c) <= h
        result[expected] = (F(o), F(c), F(_positive(volume)))
    return result


def _schedule(bars):
    result = []
    start = date(2020,1,1)
    while start < STOP:
        nxt = (start.replace(day=28)+4*DAY).replace(day=1)
        signal, entry, exit_day = start-DAY, start+DAY, nxt-DAY
        assert (entry-signal).days == 2 and signal-28*DAY >= BEGIN
        scores = {}
        for asset in NAMES:
            closes = [bars[asset][signal-k*DAY][1] for k in range(28,-1,-1)]
            scores[asset] = sum(((a-b)/a)**2 for a,b in zip(closes,closes[1:]) if b<a)
        def ordered(direction):
            ranked = sorted(NAMES,key=lambda a:(direction*scores[a],a))
            return "+".join(ranked[:3])
        result.append(dict(month=start.strftime("%Y-%m"),signal=str(signal),entry=str(entry),
                           exit=str(exit_day),quiet=ordered(1),loud=ordered(-1)))
        start = nxt
    assert len(result)==83 and sum(r["month"] >= "2024-01" for r in result)==35
    return result


def _falsification(book, terms, opening, end, quantity, budget, rate):
    """Prove which frozen constraint fails. No partial order is substituted."""
    assert (opening,end) == (date(2020,6,2),date(2020,6,30))
    minimum, least, most, step = terms
    assert step == least == minimum == 1 and quantity.denominator == 1
    first, final = book[opening][0], book[end][1]
    assert least <= quantity <= most and quantity % step == 0
    assert quantity*min(first,final) >= minimum
    assert quantity*first*(1+rate) <= budget < (quantity+1)*first*(1+rate)
    # Each limit uses the immediately preceding day's base volume.
    lo, hi = (min(most,book[d-DAY][2]//100) for d in (opening,end))
    assert lo>=quantity>hi>=least and hi*final>=minimum
    assert hi*100 <= book[end-DAY][2] < (hi+1)*100
    excess = quantity-hi
    return dict(opening=str(opening),entry_budget_cents=int(budget*100),
                qty=int(quantity),lot_max=int(most),step=int(step),minimum_usdt=int(minimum),
                entry_limit=int(lo),exit_limit=int(hi),unsupported=int(excess),
                unsupported_fraction=str(excess/quantity),
                unsupported_pct=f"{100*excess/quantity:.6f}")


def _capacity(schedule,bars,limits):
    """Exact steps and cash determine each subsequent cap. No return ranking here."""
    summaries = {}
    for capital in (8,40000):
        stats = Counter(paths=0, buys=0, sales=0, blocked=0, unresolved=0, open_at_halt=0)
        holds = []
        for rate in (F(20,10000), F(50,10000)):
            for dates in (schedule,schedule[-35:]):
                for policy in ("quiet","loud","fixed","hold","cash"):
                    before = stats.copy()
                    stats["paths"] += 1
                    cash = F(capital)
                    if policy=="cash":
                        continue
                    for rec in (dates[:1] if policy=="hold" else dates):
                        opening = date.fromisoformat(rec["entry"])
                        last = date.fromisoformat((dates[-1] if policy=="hold" else rec)["exit"])
                        budget = F(cash*10//1,100)  # 10% of pre-batch cash, floored to cents
                        names = rec.get(policy,"BNB+BTC+ETH").split("+")
                        assert len(set(names)) == 3
                        lots = []
                        for asset in sorted(names):
                            book = bars[asset]
                            minimum, qmin, qmax, step = limits[asset]
                            px = book[opening][0]
                            qty = (budget//(step*px*(1+rate)))*step
                            debit = qty*px*(1+rate)
                            assert debit<=budget<debit+step*px*(1+rate)
                            supported = (qmin <= qty <= qmax and qty*px >= minimum and
                                         qty*100 <= book[opening-DAY][2])
                            if not supported:
                                stats["blocked"] += 1
                                continue
                            assert debit <= cash
                            cash -= debit
                            stats["buys"] += 1
                            lots.append((asset,qty))
                        halted = False
                        for j,(asset,qty) in enumerate(lots):
                            book = bars[asset]
                            minimum, qmin, qmax, step = limits[asset]
                            gross = qty*book[last][1]
                            if gross < minimum or qty*100 > book[last-DAY][2]:
                                assert capital==40000 and policy=="quiet" and asset=="DOGE"
                                stats["unresolved"] += 1
                                stats["open_at_halt"] += len(lots)-j
                                holds.append(dict(first=dates[0]["month"],policy=policy,
                                             bps=int(rate*10000), day=str(last),asset=asset,
                                             prefix={k:stats[k]-before[k] for k in ("buys","sales","blocked")},
                                             capacity=_falsification(book,limits[asset],opening,last,qty,budget,rate),
                                             reason="notional" if gross < minimum else "volume"))
                                halted = True
                                break
                            assert qmin <= qty <= qmax and qty%step == 0
                            cash += gross*(1-rate)
                            stats["sales"] += 1
                        if halted:
                            break
                    assert capital != 8 or cash==8
        assert stats["paths"]==20 and stats["sales"]+stats["open_at_halt"]==stats["buys"]
        unattempted = 2*3*(3*(83+35)+2) - stats["buys"] - stats["blocked"]
        assert unattempted >= 0 and (capital != 8 or not unattempted)
        summaries[str(capital)] = dict(stats, holds=holds, unattempted=unattempted)
    return summaries


def _rebuild():
    if not __debug__:
        raise RuntimeError("audit requires assertions")
    assert sha256((TEAM/"Plan.md").read_bytes()).hexdigest()==PLAN
    manifest = json.loads(_pinned("Source.json",SOURCE))
    hashes = manifest["sources"]
    expected = {f"{folder}/{t}.csv" for folder in ("prices","support") for t in NAMES}
    assert set(hashes) == expected | {"Plan.md","Freeze.json","Reference.json","Requests.json"}
    def read(name):
        return _pinned(name,hashes[name])
    freeze = json.loads(read("Freeze.json"))
    assert read("Plan.md") and freeze["sha256"] == hashes["Plan.md"]
    frozen_at = datetime.fromisoformat(freeze["frozen_utc"])
    batches, minima, gross_limits = 0, Counter(), {}
    parts = json.loads(read("Requests.json"))
    market = json.loads(read("Reference.json"))["market"]
    start_ms = (BEGIN-EPOCH).days*MS
    bars, limits = {}, {}
    for ticker, req, ref in zip(NAMES,parts,market,strict=True):
        pair = ticker+"USDT"
        assert req["symbol"] == ref["symbol"] == pair
        assert (req["timeZone"],req["interval"]) == ("UTC","1d")
        offset = 0
        for part in req["parts"]:
            assert part["startTime"] == start_ms + offset*MS
            assert 0 < part["count"] == part["limit"] <= 1000
            offset += part["count"]
            assert part["endTime"] == start_ms + offset*MS - 1
            stamp = datetime.strptime(part["queried_utc"],"%Y-%m-%d %H:%M:%S UTC")
            assert stamp.replace(tzinfo=timezone.utc) > frozen_at
            batches += 1
        assert offset == DAYS and ref["asof"].startswith("2026-12-28 ")
        size, = ref["size"]
        assert size["filterType"] == "LOT_SIZE"
        assert _positive(size["stepSize"]) <= _positive(size["minQty"]) <= _positive(size["maxQty"])
        rule, = ref["notional"]
        assert rule["filterType"] == "NOTIONAL" and rule["applyMinToMarket"] is True
        assert rule["avgPriceMins"] == 5 and manifest["minimum"][pair] == rule["minNotional"]
        limit = _positive(rule["minNotional"])
        assert limit == (1 if ticker=="DOGE" else 5)
        gross_limits[ticker] = limit
        minima[str(int(limit))] += 1
        limits[ticker] = (F(limit),F(size["minQty"]),F(size["maxQty"]),F(size["stepSize"]))
        bars[ticker] = _check_days(read("prices/"+ticker+".csv"),read("support/"+ticker+".csv"))
    observations = sum(map(len,bars.values()))
    assert DAYS == manifest["calendar_days"] == 2587
    assert observations == manifest["price_rows"] == 31044
    assert all(v > Decimal("0.80") > Decimal("0.62") for v in gross_limits.values())
    assert manifest["count_over_ticket"] == 12
    expected = _schedule(bars)
    return expected, dict(source_sha256=SOURCE, pinned_files=len(hashes), batches=batches,
                months=len(expected), late_months=35,
                ranked_slots=6*len(expected), capacity=_capacity(expected,bars,limits),
                first=BEGIN.isoformat(), last=(STOP-timedelta(days=1)).isoformat(),
                symbols=len(NAMES), days=DAYS, rows=observations, missing=0,
                reference="2026-12-28", minimum_usdt=dict(minima),
                blocked_at_080=sum(v>Decimal(".80") for v in gross_limits.values()))


def run():
    expected, summary = _rebuild()
    schedule_raw = (TEAM/"Schedule.csv").read_bytes()
    assert sha256(schedule_raw).hexdigest()==SCHEDULE
    actual = list(csv.DictReader(io.StringIO(schedule_raw.decode("utf-8-sig"))))
    assert actual == expected, "incorrect signal, lag, exit or rank order"
    return dict(**summary,schedule_sha256=sha256(schedule_raw).hexdigest())


if __name__ == "__main__":
    print(json.dumps(run(),sort_keys=True))
