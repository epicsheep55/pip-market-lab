"""Read-only, independent PIP-240/254 clock and archived control checks."""
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal as D, localcontext, ROUND_FLOOR, ROUND_HALF_EVEN
from hashlib import sha256
import csv
import io
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
A = LAB / "teams/adaptive_cross"
O = LAB / "teams/one_portfolio"
DAY = timedelta(days=1)
EQUITIES = ("SPY", "QQQ")
COINS = ("BTC", "ETH")
ASSETS = EQUITIES+COINS
START = {"Long": "2020-01", "Late": "2024-01"}
PINS = {
    HERE.parent/"Plan.md": "34cf5742bceaf37e8caa5f8c9b5c48c91969c53a7b26f6d30bb72177b8cb60a5",
    HERE.parent/"Months.csv": "6bda8d04b48163d116b19fbb6af173dacc3bd99dce1cebe258d3cef55853aaa0",
    HERE.parent/"Trades.csv": "83dba19161484b5cfc09c2a46bdb0c47370a0228897bb5ded4f3163c985b1102",
    A/"Sources.json": "3a882ce4341ff80c5b19c8712c6551148de4b01f5310f79fe74483f103902a42",
    A/"Run.json": "66f80fd5a4eee6ec245f47c0c2ff178443924e2ed665ec3b0f29636924ba04ec",
    O/"Release.json": "8aac8cb8a19b6712cf778e424bc7e3fe36f57cd72d9445f83732e696aff6ce62",
}
POLICIES = ("Rotate", "Split", "NoSPY", "NoQQQ", "NoBTC", "NoETH", "NoCoins")
CENT, UNIT = D(".01"), D("1e-8")


def _pinned(path, digest):
    b = path.read_bytes()
    if sha256(b).hexdigest() != digest:
        raise ValueError("changed input "+path.name)
    return b


def _read(b):
    for row in csv.DictReader(io.StringIO(b.decode("ascii")), strict=True):
        assert None not in row and None not in row.values()
        yield row


def _days(first, last):
    for i in range((last-first).days+1):
        yield first+i*DAY


def _sessions():
    closed = {date(2018, 12, 5), date(2025, 1, 9)}
    fridays = "0403 0325 0414 0330 0419 0410 0402 0415 0407 0329 0418 0403"
    for year, md in enumerate(fridays.split(), 2015):
        closed.add(date.fromisoformat(str(year)+md))
        for m, day in [(1, 1), (7, 4), (12, 25)] + ([(6, 19)] if year >= 2022 else []):
            d = date(year, m, day)
            if d.weekday() == 5 and m == 1:
                continue
            closed.add(d + {5:-1, 6:1}.get(d.weekday(), 0)*DAY)
        for m, first, weekday in ((1, 15, 0), (2, 15, 0), (5, 25, 0), (9, 1, 0), (11, 22, 3)):
            d = date(year, m, first)
            closed.add(d + (weekday-d.weekday())%7*DAY)
    return [d for d in _days(date(2014,12,31), date(2026,7,17))
            if d.weekday() < 5 and d not in closed]


def _calendar():
    inputs = json.loads(_pinned(A/"Sources.json", PINS[A/"Sources.json"]))["inputs"]
    def raw(path):
        return _pinned(LAB/path, inputs["../../"+path])
    original = json.loads(raw("three_places/Source.json"))["sources"]
    sessions = _sessions()
    assert len(sessions) == 2902
    marks, opens, volume = defaultdict(dict), defaultdict(dict), defaultdict(dict)
    us = defaultdict(list)
    for d, r in zip(sessions, _read(raw("multi_asset/Adjusted.csv")), strict=True):
        assert d.isoformat() == r["Date"]
        for a in EQUITIES:
            px = D(r[a])
            assert px.is_finite() and px > 0
            marks[d][a] = px
        us[d.isoformat()[:7]].append(d)
    for a in COINS:
        prices, support = (f"{kind}/{a}.csv" for kind in ("prices", "support"))
        for name in (prices, support):
            assert original[name] == inputs["../../three_places/"+name]
        records = zip(_days(date(2019,11,1),date(2026,11,30)), _read(raw("three_places/"+prices)),
                      _read(raw("three_places/"+support)), strict=True)
        n = 0
        for d, r, s in records:
            n += 1
            stamp = (d-date(1970,1,1)).days*86_400_000
            assert d.isoformat() == r["date"] and int(s["trades"]) > 0
            assert int(s["open_ms"]) == stamp and int(s["close_ms"]) == stamp+86_399_999
            o, h, l, c = (D(r[k]) for k in ("open","high","low","close"))
            assert 0 < l <= min(o,c) <= max(o,c) <= h and h.is_finite()
            pxvol = D(s["volume"])
            assert pxvol.is_finite() and pxvol > 0
            opens[d][a], marks[d][a], volume[d][a] = o, c, pxvol
        assert n == 2587
    for d in _days(date(2019,11,1),date(2026,6,30)):
        if d not in marks or "SPY" not in marks[d]:
            # Only a scheduled non-session may use the last equity close as a mark.
            for a in EQUITIES:
                marks[d][a] = marks[d-DAY][a]
        assert set(marks[d]) == set(ASSETS)
    months = {m:ds for m, ds in us.items() if "2020-01" <= m <= "2026-06"}
    assert len(months) == 78 and all(17 <= len(ds) <= 23 for ds in months.values())
    return months, marks, opens, volume


def _controls():
    run = json.loads(_pinned(A/"Run.json", PINS[A/"Run.json"]))["files"]
    prior = json.loads(_pinned(O/"Release.json", PINS[O/"Release.json"]))["files"]
    def rows(folder, file):
        digest = prior[file] if folder == O else run[file]["sha256"]
        for r in _read(_pinned(folder/file,digest)):
            if r["mode"] != "Keep" or r["span"] not in START:
                continue
            name = "SPY" if r["policy"] == "Index" else r["policy"]
            if name in ("SPY", "Mix", "Cash") or folder == A and name == "QQQ":
                yield (r["span"], name, r["cost"]), r
    accounts = dict(rows(A,"Accounts.csv"))
    monthly = {(key,r["month"]):r for key,r in rows(A,"Months.csv")}
    assert len(accounts) == 16 and len(monthly) == 864
    shared = 0
    for key, old in rows(O,"Months.csv"):
        new = monthly[key,old["month"]]
        for field in "economic liquid change due paid cash open_cost realized fees buys sales closures refused".split():
            assert D(old[field]) == D(new["basis" if field=="open_cost" else field])
        shared += 1
    assert shared == 648
    for (span,name,cost), account in accounts.items():
        items = [r for (k,_),r in monthly.items() if k==(span,name,cost)]
        assert len(items) == (78 if span=="Long" else 30)
        assert all(D(r["paid"]) == D(r["due"]) == 0 for r in items)
        value = D(40000)
        for r in items:
            assert abs(value+D(r["change"])-D(r["economic"])) < D("1e-30")
            assert D(r["economic"]) == D(r["liquid"]) and not D(r["refused"])
            value = D(r["economic"])
        assert all(D(items[-1][f]) == D(account[f]) for f in ("economic","cash","fees"))
        assert D(account["economic"]) == D(account["cash"]) and not D(items[-1]["basis"])
        assert all(sum(int(r[f]) for r in items)==int(account[f]) for f in ("buys","sales","closures"))
        if name == "Cash":
            assert all(D(r["cash"]) == 40000 and not D(r["fees"]) for r in items)
    return dict(controls=len(accounts), control_months=len(monthly), shared_240_months=shared,
                shared_240_fields=13*shared)


def _same(field, actual, expected, key):
    if abs(D(actual)-expected) > D("0.00000000000051"):
        raise ValueError((key,field,"amount mismatch"))


def _weights(policy, previous, prior):
    # Cross multiply, with SPY winning a tie. Use no first-session input here.
    winner = "SPY" if prior["SPY"]*previous["QQQ"] >= prior["QQQ"]*previous["SPY"] else "QQQ"
    weights = {a: D(".4") if policy=="Split" else D(".8")*int(a==winner) for a in EQUITIES}
    weights.update(BTC=D(".1"), ETH=D(".1"))
    for a in ASSETS:
        if policy=="No"+a or (policy=="NoCoins" and a in COINS):
            weights[a] = D(0)
    assert sum(weights.values()) <= 1 and min(weights.values()) >= 0
    # Fresh $8 account. If no first budget clears $10 it stays cash for the next month.
    assert all(8*w < 10 for w in weights.values())
    return winner, weights


def _check_path(key, months, marks, opens, volume, summaries, orders):
    span, policy, cost = key
    us = {m:ds for m,ds in months.items() if m>=START[span]}
    flat = {a: int(a in EQUITIES) for a in ASSETS}
    rate = {a: D((5 if a in EQUITIES else 20) if cost=="Base"
                 else (20 if a in EQUITIES else 50))/10000 for a in ASSETS}
    def charge(a,gross):
        return flat[a]+gross*rate[a]
    held = dict.fromkeys(ASSETS,D(0))
    basis = held.copy()
    cash = last = D(40000)
    realized = fees = D(0)
    counters = Counter()
    for index,(m,dates) in enumerate(us.items()):
        k = key+(m,)
        row, trades = summaries.pop(k), orders.pop(k, [])
        first = date.fromisoformat(m+"-01")
        end = (first.replace(day=28)+4*DAY).replace(day=1)-DAY
        prior = marks[first-DAY]
        prev = marks[(first-DAY).replace(day=1)-DAY]
        winner, weights = _weights(policy,prev,prior)
        assert row["winner"] == winner
        # Mark the actual holdings before looking at the recorded current trades.
        gross = cash+sum(held[a]*prior[a] for a in ASSETS)
        delta = {a:gross*weights[a]-held[a]*prior[a] for a in ASSETS}
        buy_session = dates[4] if index else dates[0]
        assert not index or buy_session > dates[0]+DAY
        pending = D(0)
        counts = Counter()
        posted = {}
        for t in trades:
            pair = t["leg"], t["name"]
            assert pair not in posted
            posted[pair] = t
        assert list(posted) == [(leg,a) for leg in ("Sell","Buy","End") for a in ASSETS if (leg,a) in posted]
        for leg in ("Sell", "Buy", "End"):
            if leg=="End" and index != len(us)-1:
                continue
            if leg=="Buy":
                # Receivables are unavailable between sales and session five.
                assert not pending or index and buy_session == dates[4]
                cash += pending
                pending = D(0)
            event = {"Sell":dates[0],"Buy":buy_session,"End":dates[-1]}[leg]
            coin_day = end if leg=="End" else event+DAY
            prices = {a:marks[event][a] for a in EQUITIES}
            prices.update({a:(marks if leg=="End" else opens)[coin_day][a] for a in COINS})
            for a in ASSETS:
                if leg=="Buy" and a=="BTC":
                    cap = (cash + sum(held[s]*prices[s] for s in ASSETS))/10
                t = posted.pop((leg,a), None)
                px = prices[a]
                amount = D(0)
                if leg=="End" or leg=="Sell" and not weights[a]:
                    amount = held[a]
                elif leg=="Sell" and delta[a] <= -10:
                    amount = (-delta[a]/prior[a]).quantize(UNIT,rounding=ROUND_FLOOR)
                elif leg=="Buy" and delta[a] >= 10:
                    allowance = min(cash,delta[a])
                    if a in COINS:
                        allowance = min(allowance, max(D(0),cap-held[a]*px))
                    budget = allowance.quantize(CENT,rounding=ROUND_FLOOR)
                    if budget >= 10:
                        amount = ((budget-flat[a])/(px*(1+rate[a]))).quantize(UNIT,rounding=ROUND_FLOOR)
                if amount and a in COINS:
                    volume_date = (end if leg=="End" else event)-DAY
                    if amount*100 > volume[volume_date][a] or amount*px < 5:
                        assert leg=="Buy"
                        counts["refused"] += 1
                        amount = D(0)
                if not amount:
                    assert t is None, (k,leg,a,"unexpected order")
                    continue
                assert t is not None and D(t["units"]) == amount, (k,leg,a,"missing or wrong units")
                assert t["day"] == (coin_day if a in COINS else event).isoformat()
                units = D(t["units"])
                value = px*units
                fee = charge(a,value)
                pnl = D(0)
                if leg=="Buy":
                    debit = value+fee
                    assert not pending and debit <= budget <= cash
                    assert a not in COINS or held[a]*px+debit <= cap
                    cash -= debit
                    held[a] += units
                    basis[a] += debit
                    counts["buys"] += 1
                else:
                    assert value > fee and 0 < units <= held[a]
                    release = basis[a] if units==held[a] else basis[a]*units/held[a]
                    pnl = value-fee-release
                    pending += value-fee
                    basis[a] -= release
                    held[a] -= units
                    counts["sales"] += 1
                    counts["closures"] += int(not held[a])
                fees += fee
                realized += pnl
                assert int(t["closed"]) == int(not held[a])
                for field, number in {"gross":value,"charge":fee,"realized":pnl,
                                      "settled_cash":cash,"pending":pending}.items():
                    _same(field,t[field],number,k)
                counters["tickets"] += 1
                counters["coin_tickets"] += int(a in COINS)
        assert not posted
        cash += pending
        net = cash
        gross_mark = cash+sum(held[a]*marks[end][a] for a in ASSETS)
        counters["months_over_coin_limit_after_drift"] += int(any(
            10*held[a]*marks[end][a] > gross_mark for a in COINS))
        for a,u in held.items():
            if u:
                marked = u*marks[end][a]
                net += marked-charge(a,marked)
        for f,v in dict(cash=cash,basis=sum(basis.values()),realized=realized,fees=fees,
                        liquid=net,change=net-last).items():
            _same(f,row[f],v,k)
        for f in ("sales","buys","closures","refused"):
            assert int(row[f]) == counts[f]
        assert abs(cash+sum(basis.values())-realized-40000) < D("1e-30")
        counters.update(counts)
        counters["months"] += 1
        last = net
    assert not any(held.values()) and not any(basis.values())
    return counters


def _ledgers(calendar):
    summaries, orders = {}, defaultdict(list)
    for file in ("Months.csv","Trades.csv"):
        for row in _read(_pinned(HERE.parent/file, PINS[HERE.parent/file])):
            key = tuple(row[n] for n in ("span","policy","cost","month"))
            if file=="Months.csv":
                assert key not in summaries
                summaries[key]=row
            else:
                orders[key].append(row)
    result = Counter()
    for span in START:
        for p in POLICIES:
            for c in ("Base","Stress"):
                result.update(_check_path((span,p,c),*calendar,summaries,orders))
                result["paths"] += 1
    assert not summaries and not orders and result["months"] == 1512
    result.setdefault("refused",0)
    return dict(result)


def run():
    if not __debug__:
        raise RuntimeError("checks require assertions")
    with localcontext(prec=50, rounding=ROUND_HALF_EVEN):
        _pinned(HERE.parent/"Plan.md", PINS[HERE.parent/"Plan.md"])
        months, marks, opens, volume = _calendar()
        return dict(**_controls(), us_sessions=len(_sessions()), calendar_months=len(months),
                    coin_days_each=len(opens), max_eight_budget="8.00", minimum_buy_budget="10.00",
                    audit=_ledgers((months,marks,opens,volume)))


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
