"""Independent PIP-161 interval reconstruction, from released BTCUSDT daily bars only."""
import csv
import hashlib
import json
import sys
from collections import Counter
from datetime import date, timedelta
from fractions import Fraction as F
from pathlib import Path
from statistics import median
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
TEAM = HERE.parent
SRC = TEAM.parent / "vibe_cross"
BEGIN, FIRST, LAST = map(date.fromisoformat, ("2023-11-01", "2024-01-01", "2026-11-30"))
WARM, COUNT = (FIRST - BEGIN).days, (LAST - FIRST).days + 1
BUDGET, SIZE, LIMIT = 8_000_000, 620_000, 820_000
TERMS = {"standard": (20, 3100), "stress": (50, 6200)}
FREEZE = "9ec7d6df568ec5338e79d04d8c78d505faa6524e9297ad7feb755df2ab6844fc"
SOURCE_HASH = {
    "Plan.md": "ed7df8b289ea936910436cf1a6425674c84eddfcbf0930e1e5b31b5f221fe180",
    "Release.json": "b243fd2109d660f588b629d6d55adffc9fc470bf5c14dc1ed075ce1df314d024",
    "Prices.csv": "da6c9528b9a3f7948fd9a29ee5fe98b776836d020cb5f3ec705bfe5cfe269fad",
}


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def read_table(file):
    with file.open("r", encoding="utf-8-sig", newline="") as fp:
        return list(csv.DictReader(fp))


def write_json(file, data):
    expected = (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if sys.argv[1:] == ["record"]:
        (HERE / file).write_bytes(expected)
    else:
        assert (HERE / file).read_bytes() == expected, file


class Bar(NamedTuple):
    day: str
    opening: F
    low: F
    closing: F


def prices():
    assert sys.version_info[:2] == (3, 12) and __debug__
    assert digest(TEAM / "Freeze.json") == FREEZE
    freeze = json.loads((TEAM / "Freeze.json").read_text())
    assert digest(TEAM / "Plan.md") == freeze["plan_sha256"]
    for name, token in freeze["PIP-153"].items():
        assert digest(SRC / name) == token, name
    for name, token in SOURCE_HASH.items():
        assert digest(SRC / name) == token, name
    release = json.loads((SRC / "Release.json").read_text())
    for name in ("Daily.csv", "Prices.csv", "Trades.csv", "Summary.json"):
        assert digest(SRC / name) == release["files"][name], name
    return validated(read_table(SRC / "Prices.csv"))


def validated(rows):
    assert len(rows) == WARM + COUNT == 1126
    out = []
    for i, row in enumerate(rows):
        assert row["date"] == (BEGIN + timedelta(days=i)).isoformat(), ("gap or duplicate", i)
        o, h, l, c = (F(row[key]) for key in ("open", "high", "low", "close"))
        assert 0 < l <= min(o, c) <= max(o, c) <= h
        out.append(Bar(row["date"], o, l, c))
    return out


def signals(rows):
    # SMA20 > SMA50 iff the last 20 average exceeds that of the preceding 30.
    closes = [r.closing for r in rows]
    signs = {i: 3 * sum(closes[i - 20:i]) - 2 * sum(closes[i - 50:i - 20])
             for i in range(50, len(closes))}
    return ["up" if signs[i - 1] <= 0 < signs[i] else
            "down" if signs[i - 1] >= 0 > signs[i] else "flat"
            for i in range(WARM, len(rows))]


def affordable(balance, fixed):
    gross_commitment = SIZE + 2 * fixed
    return gross_commitment <= LIMIT and 10 * gross_commitment <= balance


def net(buy, sell, terms):
    bp, fixed = terms
    recovery = F(SIZE) * sell / buy * (1 - F(bp, 10000)) ** 2
    return int(recovery) - SIZE - 2 * fixed


class Sale(NamedTuple):
    start: int
    end: int
    price: F
    reason: str
    pnl: int


def liquidate(bars, start, last, terms, scheduled_open=None, stop=True):
    buy = bars[start].opening
    barrier = buy * F(17, 20) if stop else 0
    for i in range(start, last + 1):
        b = bars[i]
        if b.opening < barrier:
            px, reason = b.opening, "gap"
        elif b.opening == barrier:
            px, reason = barrier, "stop"
        elif i == scheduled_open:
            px, reason = b.opening, "cross"
        elif b.low <= barrier:
            px, reason = barrier, "stop"
        elif i == last:
            px, reason = b.closing, "end"
        else:
            continue
        return Sale(start, i, px, reason, net(buy, px, terms))
    raise AssertionError("unpriced exit")


def series(bars, trigger, case, rule):
    terms = TERMS[case]
    timing = trigger if rule == "sma" else ["flat"] * len(bars)
    upward = [i for i, s in enumerate(timing) if s == "up"] if rule == "sma" else [0]
    downward = [i for i, s in enumerate(timing) if s == "down"]
    denied = blocked = 0
    book = BUDGET
    lots = []
    for i in upward:
        if lots and i <= lots[-1].end:
            blocked += 1
            continue
        if not affordable(book, terms[1]):
            denied += 1
            continue
        close = next((j for j in downward if j > i), None)
        sale = liquidate(bars, i, len(bars) - 1, terms, close, rule == "sma")
        lots.append(sale)
        book += sale.pnl
    opened = {s.start: s for s in lots}
    sold = {s.end: s for s in lots}
    marks = {}
    for s in lots:
        for i in range(s.start, s.end):
            assert i not in marks and i not in sold
            marks[i] = net(bars[s.start].opening, bars[i].closing, terms)
    settled = BUDGET
    days = []
    for i, b in enumerate(bars):
        if i in sold:
            settled += sold[i].pnl
        days.append(dict(date=b.day, signal=timing[i], entry=int(i in opened),
                         exit=sold[i].reason if i in sold else "none",
                         settled=settled, equity=settled + marks.get(i, 0)))
    assert book == settled == days[-1]["equity"]
    return lots, days, denied, blocked


def drawdown(days):
    peak, trough = BUDGET, BUDGET
    peak_day = None
    worst = F(0)
    record = None
    for i, x in enumerate(days):
        account = x["equity"]
        if account > peak:
            peak, peak_day = account, x["date"]
        delta = F(account - peak, peak)
        if delta < worst:
            worst = delta
            record = (peak, peak_day, account, i)
    assert record
    peak, peak_day, trough, idx = record
    recovered = next((x["date"] for x in days[idx+1:] if x["equity"] >= peak), None)
    return dict(peak=peak, peak_day=peak_day, trough=trough, trough_day=days[idx]["date"],
                signed_percent=round(float(worst * 100), 8), recovery=recovered)


def stats(bars, case, rule, run):
    lots, days, denied, blocked = run
    best = max([0] + [s.pnl for s in lots])
    gross = sum(int(SIZE * s.price / bars[s.start].opening) - SIZE for s in lots)
    profit = sum(s.pnl for s in lots)
    exits = Counter(s.reason for s in lots)
    return dict(case=case, rule=rule, days=len(bars), basis_points=TERMS[case][0],
                fixed=TERMS[case][1], below_min_buys=len(lots),
                below_min_sales=sum(SIZE * s.price / bars[s.start].opening < 5_000_000 for s in lots),
                buys=len(lots), closed=len(lots), gross=gross, cost=gross-profit, net=profit,
                best_gain=best, net_without_best=profit-best, ending=BUDGET+profit,
                denied=denied, blocked=blocked, up=sum(x["signal"] == "up" for x in days),
                down=sum(x["signal"] == "down" for x in days),
                wins=sum(s.pnl > 0 for s in lots), losses=sum(s.pnl < 0 for s in lots),
                ties=sum(s.pnl == 0 for s in lots),
                exits={r: exits[r] for r in ("cross", "end", "gap", "stop")},
                exposed_days=sum(s.end-s.start+1 for s in lots),
                held_at_close_days=sum(s.end-s.start for s in lots),
                net_breach=sum(s.pnl < -93_000 for s in lots),
                price_breach=sum(s.price < bars[s.start].opening * F(17, 20) for s in lots),
                max_drawdown=drawdown(days), missing_exits=0)


def row_key(row, keys):
    return tuple(str(row[k]) for k in keys)


def original(bars, trigger):
    daily, trades = [], []
    source = json.loads((SRC / "Summary.json").read_text())
    summaries = []
    for y in ("2024", "2025", "2026"):
        chosen = [i for i, b in enumerate(bars) if b.day.startswith(y)]
        calendar = [bars[i] for i in chosen]
        timing = [trigger[i] for i in chosen]
        for case in TERMS:
            for rule in ("sma", "hold"):
                run = series(calendar, timing, case, rule)
                summary = stats(calendar, case, rule, run)
                summary.pop("blocked")
                summary["year"] = int(y)
                summaries.append(summary)
                for d in run[1]:
                    daily.append(dict(d, year=y, case=case, rule=rule))
                for s in run[0]:
                    trades.append(dict(year=y, case=case, rule=rule, entry_date=calendar[s.start].day,
                                       exit_date=calendar[s.end].day, reason=s.reason, net=s.pnl))
    for filename, generated in (("Daily.csv", daily), ("Trades.csv", trades)):
        archived = read_table(SRC / filename)
        keys = list(archived[0])
        assert Counter(row_key(x, keys) for x in archived) == Counter(row_key(x, keys) for x in generated), filename
    assert len(summaries) == len(source["windows"])
    for got, want in zip(summaries, source["windows"]):
        assert got == want, [(k, got[k], want[k]) for k in got if got[k] != want[k]]
    return dict(daily_rows=len(daily), trades=len(trades), summaries=len(summaries))


def planned_intervals(lots, shift, n):
    # Rotate by starting date plus the original elapsed days. A seam splits the
    # schedule if the elapsed time would require bars after the sample.
    translated = []
    for s in lots:
        start = (s.start + shift) % n
        end = start + (s.end - s.start)
        if end >= n:
            return None
        translated.append((start, end, s.reason in ("cross", "gap")))
    translated.sort()
    assert all(x[1] < y[0] for x, y in zip(translated, translated[1:])), "overlap"
    return translated


def placement(bars, shifted, case, stop, occupied):
    balance = BUDGET
    realized = set()
    summary = dict(net=0, planned_days=sum(e-s+1 for s, e, _ in shifted),
                   realized_days=0, truncations=0, denied=0, missing_entries=0, missing_exits=0,
                   closed=0, gaps=0, stop_open=0, stop_day=0, scheduled_open=0, scheduled_close=0,
                   overlap_days=0, below_min_buy=0, below_min_sale=0)
    actual = []
    for start, end, at_open in shifted:
        if not affordable(balance, TERMS[case][1]):
            summary["denied"] += 1
            continue
        x = liquidate(bars, start, end, TERMS[case], end if at_open else None, stop)
        actual.append(x)
        balance += x.pnl
        summary["truncations"] += x.end < end
        summary["closed"] += 1
        summary["below_min_buy"] += SIZE < 5_000_000
        summary["below_min_sale"] += SIZE * x.price / bars[start].opening < 5_000_000
        if x.reason == "stop":
            label = "stop_open" if bars[x.end].opening == x.price else "stop_day"
        else:
            label = {"cross":"scheduled_open", "gap":"gaps", "end":"scheduled_close"}[x.reason]
        summary[label] += 1
        realized.update(range(start, x.end + 1))
    summary.update(net=balance - BUDGET, realized_days=len(realized),
                   overlap_days=len(realized & occupied))
    return summary, actual


def controls(bars, cases):
    base = cases["standard","sma"][0]
    occupied = {i for s in base for i in range(s.start, s.end + 1)}
    rows = []
    attempts = []
    aggregate = {}
    for case in TERMS:
        for mode in ("stopped", "duration"):
            accepted = []
            for offset in range(len(bars)):
                shifted = planned_intervals(base, offset, len(bars))
                status = "baseline" if not offset else "seam" if shifted is None else "included"
                record = dict(case=case, mode=mode, offset=offset, status=status)
                if shifted is not None:
                    entry, paths = placement(bars, shifted, case, mode == "stopped", occupied)
                    assert entry["planned_days"] == len(occupied)
                    assert not entry["denied"] and len(paths) == len(shifted)
                    cash = BUDGET
                    lot_ids = {(s.start + offset) % len(bars): lot for lot, s in enumerate(base, 1)}
                    for s, (start, target, op) in zip(paths, shifted):
                        # The public table uses the original interval number even
                        # when rotation makes it first in chronological order.
                        lot = lot_ids[start]
                        opening = bars[s.start].opening
                        raw = int(SIZE * s.price / opening)
                        reason = {"cross":"scheduled_open", "end":"scheduled_close", "gap":"gap",
                            "stop": ("stop_open" if bars[s.end].opening == s.price else "stop_day")}[s.reason]
                        attempts.append(dict(case=case,mode=mode,offset=offset,lot=lot,start=bars[start].day,
                            planned_end=bars[target].day, scheduled_phase="open" if op else "close",
                            cash_before=cash, actual_end=bars[s.end].day, reason=reason,
                            entry_1e10=int(opening * 10**10), sale_1e10=int(s.price * 10**10),
                            gross_sale=raw, expenses=raw-SIZE-s.pnl, net=s.pnl, cash_after=cash+s.pnl))
                        cash += s.pnl
                    record.update(entry)
                    if mode=="duration":
                        assert entry["realized_days"] == entry["planned_days"]
                    if offset == 0:
                        zero = entry["net"]
                        if mode == "stopped":
                            assert cases[case, "sma"][0] == paths
                    else:
                        accepted.append(entry)
                rows.append(record)
            profits = [x["net"] for x in accepted]
            hit = sum(n >= zero for n in profits)
            days = [x["realized_days"] for x in accepted]
            overlap = [x["overlap_days"] for x in accepted]
            aggregate[case+"_"+mode] = dict(baseline=zero, included=len(profits),
                excluded=len(bars)-1-len(profits), at_least=hit, ties=profits.count(zero),
                share=hit / len(profits), median=median(profits), minimum=min(profits),
                maximum=max(profits), exposure_range=[min(days),max(days)],
                median_days=median(days), median_overlap=median(overlap),
                overlap_range=[min(overlap),max(overlap)], profitable=sum(n>0 for n in profits),
                gaps=sum(x["gaps"] for x in accepted), denied=sum(x["denied"] for x in accepted),
                truncated=sum(x["truncations"] for x in accepted),
                truncated_paths=sum(x["truncations"] > 0 for x in accepted))
    return rows, aggregate, attempts


def annual_and_monthly(bars, case, rule, run):
    lots, days, _, _ = run
    records = []
    for width in (4, 7):
        periods = sorted({x.day[:width] for x in bars})
        for p in periods:
            ids = [i for i, b in enumerate(bars) if b.day.startswith(p)]
            left, right = min(ids), max(ids)
            eq0 = BUDGET if not left else days[left - 1]["equity"]
            e1 = days[right]["equity"]
            r1 = sum(t.pnl for t in lots if t.end <= right)
            r0 = sum(t.pnl for t in lots if t.end < left)
            assert days[right]["settled"] == BUDGET + r1
            records.append(dict(case=case, rule=rule, period=p,
                first=bars[left].day, last=bars[right].day, opening_equity=eq0, closing_equity=e1,
                opening_settled=BUDGET+r0, closing_settled=BUDGET+r1, equity_change=e1-eq0,
                settled_change=r1-r0, sales=sum(t.end in ids for t in lots),
                entries=sum(t.start in ids for t in lots),
                days_exposed=sum(max(0, min(right, t.end) - max(left, t.start) + 1) for t in lots),
                carried_in=sum(t.start < left <= t.end for t in lots),
                carried_out=sum(t.start <= right < t.end for t in lots)))
    for width in (4, 7):
        for field in ("equity_change", "settled_change"):
            assert sum(x[field] for x in records if len(x["period"])==width) == days[-1]["settled"]-BUDGET
    return records


def cost_ledger(bars, lots, rule, case, terms):
    account = BUDGET
    ledger = []
    for s in lots:
        assert affordable(account, terms[1])
        buy = bars[s.start].opening
        pre_fee = int(SIZE * s.price / buy)
        pnl = net(buy, s.price, terms)
        recovery = pnl + SIZE + 2 * terms[1]
        ledger.append(dict(case=case, rule=rule, entry_date=bars[s.start].day, exit_date=bars[s.end].day,
                    reason=s.reason, gross_proceeds=pre_fee, proportional_drag=pre_fee - recovery,
                    fixed_drag=2 * terms[1], proceeds_before_fixed=recovery, net=pnl,
                    settled_before=account, settled_after=account + pnl,
                    crosses_year=int(bars[s.start].day[:4] != bars[s.end].day[:4]),
                    loss_beyond_15_percent=int(pnl < -93_000),
                    buy_below_reference=int(SIZE < 5_000_000), sale_below_reference=int(pre_fee < 5_000_000)))
        account += pnl
    gross = sum(t["gross_proceeds"] - SIZE for t in ledger)
    profit = account - BUDGET
    pos = sum(max(0, t["net"]) for t in ledger)
    best = max(ledger, key=lambda t: t["net"])
    top = max(best["net"], 0)
    stats = dict(closed=len(ledger), wins=sum(t["net"]>0 for t in ledger),
            losses=sum(t["net"]<0 for t in ledger), ties=sum(t["net"]==0 for t in ledger),
            net=profit, positive_net_sum=pos, negative_net_sum=profit-pos, best_gain=top,
            best_entry=best["entry_date"], best_exit=best["exit_date"],
            best_percent_of_positive=round(100*top/pos, 8) if pos else None, net_without_best=profit-top,
            ending=account, gross=gross, cost=gross-profit,
            proportional_drag=sum(t["proportional_drag"] for t in ledger),
            fixed_drag=sum(t["fixed_drag"] for t in ledger),
            below_min_buys=sum(t["buy_below_reference"] for t in ledger),
            below_min_sales=sum(t["sale_below_reference"] for t in ledger),
            net_breach=sum(t["loss_beyond_15_percent"] for t in ledger),
            missing_exits=0, denied=0, skipped_while_held=0,
            cross_year=sum(t["crosses_year"] for t in ledger), sales_short_of_100=max(0, 100-len(ledger)))
    assert stats["proportional_drag"] + stats["fixed_drag"] == stats["cost"]
    return ledger, stats


def trading_rows(bars, rule, case, run):
    lots, days, denied, blocked = run
    assert denied == blocked == 0
    daily = []
    trades = []
    fixed = 2 * TERMS[case][1]
    account = BUDGET
    phase = {s.end: ("close" if s.reason == "end" else "day" if s.reason == "stop"
                     and bars[s.end].opening != s.price else "open") for s in lots}
    for s in lots:
        buy = bars[s.start].opening
        gross = int(SIZE * s.price / buy)
        trades.append(dict(case=case, rule=rule, entry_date=bars[s.start].day, exit_date=bars[s.end].day,
                 reason=s.reason, exit_phase=phase[s.end], entry_price=buy, exit_price=s.price, net=s.pnl,
                 exposed_days=s.end-s.start+1, balance_before=account, balance_after=account+s.pnl,
                 permitted=min(LIMIT, account//10), reserved=SIZE+fixed, gross_sale=gross,
                 after_rate=s.pnl+SIZE+fixed, fixed_both=fixed, cost=gross-SIZE-s.pnl,
                 price_breach=int(s.price < buy*F(17,20)), net_breach=int(s.pnl < -93000),
                 below_min_buy=int(SIZE < 5_000_000), below_min_sale=int(gross < 5_000_000)))
        account += s.pnl
    for i, d in enumerate(days):
        held = any(s.start <= i < s.end for s in lots)
        busy = any(s.start <= i <= s.end for s in lots)
        amount = (SIZE + fixed) * held
        daily.append(dict(d, year=d["date"][:4], case=case, rule=rule, exit_phase=phase.get(i, "none"),
                     exposed=int(busy), held_at_close=int(held), reserved=amount,
                     free_cash=d["settled"] - amount, denied=0, blocked=0,
                     down_flat=int(d["signal"] == "down" and not busy)))
    return daily, trades


def match_table(filename, made):
    seen = read_table(TEAM / filename)
    headers = list(seen[0])
    assert set(headers) == set().union(*(set(r) for r in made)), filename
    def normalized(r):
        return tuple(str(F(r[k])) if k in {"entry_price", "exit_price"} else str(r.get(k, "")) for k in headers)
    x = Counter(normalized(r) for r in seen)
    y = Counter(normalized(r) for r in made)
    assert x == y, (filename, next(iter(x-y), None), next(iter(y-x), None))
    return dict(rows=len(seen), columns=len(headers), cells=len(seen)*len(headers))


def challenges():
    passed = []
    def expect_invalid(name, f):
        try:
            f()
        except AssertionError:
            passed.append(name)
        else:
            raise AssertionError(name)
    rows = read_table(SRC / "Prices.csv")
    expect_invalid("missing last day", lambda: validated(rows[:-1]))
    expect_invalid("duplicate day", lambda: validated([rows[0]] + rows[:-1]))
    expect_invalid("unordered dates", lambda: validated([rows[1], rows[0]] + rows[2:]))
    expect_invalid("negative low", lambda: validated([{**rows[0], "low":"-1"}] + rows[1:]))
    expect_invalid("open above high", lambda: validated([{**rows[0], "high":"1"}] + rows[1:]))
    def bar(o, low=None, close=None):
        return Bar("test", F(o), F(o if low is None else low), F(o if close is None else close))
    old = [bar(100)] * WARM
    assert signals(old + [bar(101), bar(99)]) == ["flat", "up"]
    assert signals(old + [bar(99), bar(101)]) == ["flat", "down"]
    assert signals(old + [bar(100), bar(100)]) == ["flat", "flat"]
    passed.extend(["next-open rise from equality", "next-open fall from equality", "equality alone"])
    for desc, sample, scheduled, reason, expected in (
        ("open gap beats cross", [bar(100),bar(83,80)],1,"gap",83),
        ("open equality beats cross", [bar(100),bar(85,80)],1,"stop",85),
        ("open sale beats later low", [bar(100),bar(86,80)],1,"cross",86),
        ("entry day exact touch", [bar(100,85)],None,"stop",85),
        ("final close", [bar(100,86,97)],None,"end",97)):
        t = liquidate(sample, 0, len(sample)-1, TERMS["standard"], scheduled)
        assert t.reason == reason and t.price == expected
        passed.append(desc)
    r = series([bar(100), bar(80), bar(105), bar(99)], ["up","up","flat","up"],"standard","sma")
    assert [x.start for x in r[0]] == [0, 3] and r[-1]==1
    passed.append("no reentry on gap or before fresh rise")
    assert affordable(6_262_000, 3100) and not affordable(6_261_999, 3100)
    assert affordable(10_000_000, 100_000) and not affordable(10_000_000, 100_001)
    passed.extend(["10% budget boundary", "82-cent cap boundary"])
    assert net(F(100), F(85), TERMS["standard"]) == -101_306
    assert net(F(100), F(85), TERMS["stress"]) == -110_657
    assert net(F(1), F(1), (0,0)) == 0
    passed.extend(["standard stop net", "stress stop net", "no-fee parity"])
    eg = [Sale(0, 1, F(99), "cross", 0), Sale(3, 4, F(99), "cross", 0)]
    assert planned_intervals(eg, 1, 5) is None
    assert planned_intervals(eg, 2, 5) == [(0,1,True),(2,3,True)]
    passed.extend(["seam rejection", "intact rotation"])
    expect_invalid("overlap rejection", lambda: planned_intervals([eg[0], eg[0]],0,5))
    days = [dict(date=str(i), equity=BUDGET + n) for i,n in enumerate([3,3,-4,-4,1,3])]
    dd = drawdown(days)
    assert (dd["peak_day"],dd["trough_day"],dd["recovery"]) == ("0","2","5")
    passed.append("first high, low and recovery on ties")
    return passed


def verify_team_summary(root, stats_rows, periods, trades, daily):
    data = json.loads((root / "Summary.json").read_text())
    assert data["freeze_sha256"] == FREEZE
    for name in ("Daily.csv","Trades.csv"):
        assert digest(root / "common_clock" / name) == data["common_clock_sha256"][name]
    assert data["days"] == COUNT and not data["missing_days"] and not data["unseen_observations"]
    resets = read_table(SRC / "Trades.csv")
    for case in TERMS:
        d = data["cases"][case]
        for rule in ("sma","hold"):
            s = stats_rows[case+"_"+rule]
            def select(table):
                return [r for r in table if (r["case"],r["rule"]) == (case,rule)]
            years = []
            m = {}
            observations = select(periods)
            for k in ("equity_change","settled_change"):
                vals = [x[k] for x in observations if len(x["period"])==7]
                m[k] = dict(positive=sum(n>0 for n in vals), negative=sum(n<0 for n in vals), zero=vals.count(0))
            for p in observations:
                if len(p["period"]) == 4:
                    years.append(dict(period=p["period"],mark=p["equity_change"], realized=p["settled_change"],
                        sales=p["sales"], short_of_100=100-p["sales"] if rule=="sma" else None,
                        ex_mark=s["net"]-p["equity_change"], ex_realized=s["net"]-p["settled_change"]))
            def keyed(rows):
                return {r["entry_date"]:dict(entry_date=r["entry_date"],exit_date=r["exit_date"],
                        reason=r["reason"],net=int(r["net"])) for r in select(rows)}
            old, new = keyed(resets), keyed(trades)
            keys = set(old) | set(new)
            alterations = [dict(reset=old.get(k),continuous=new.get(k)) for k in sorted(keys)
                if old.get(k)!=new.get(k)]
            prev = sum(r["net"] for r in old.values())
            comparison = dict(common_entries=len(set(old)&set(new)),unchanged_sales=len(keys)-len(alterations),
                reset_sales=len(old),continuous_sales=len(new),reset_sum=prev,continuous_net=s["net"],
                difference=s["net"]-prev,changes=alterations)
            expected = dict(net=s["net"], ending=s["ending"], expenses=s["cost"], sales=s["closed"],
                best_gain_removed_net=s["net_without_best"], best_net_gain=s["best_gain"], by_month=m,
                yearly=years, reset_comparison=comparison,short_of_100=100-len(new) if rule=="sma" else None,
                open_at_final_close=0,days_exposed=s["exposed_days"],
                minimum_free_cash=min(r["free_cash"] for r in select(daily)), unpriced_sales=0, overlaps=0,
                denied=s["denied"],blocked=s["blocked"],below_reference_entries=s["below_min_buys"],
                below_reference_sales=s["below_min_sales"])
            assert all(d[rule][k] == v for k,v in expected.items()), (case,rule,
                [(k,d[rule][k],v) for k,v in expected.items() if d[rule][k] != v])
        assert d["relative_to_hold"] == d["sma"]["net"] - d["hold"]["net"]
        assert d["without_best_relative_to_hold"] == d["sma"]["best_gain_removed_net"] - d["hold"]["net"]
        assert d["positive_mark_each_period"] == all(x["mark"]>0 for x in d["sma"]["yearly"])
    sm = stats_rows["standard_sma"]
    hd = stats_rows["standard_hold"]
    expected = dict(standard_beats_cash=sm["net"]>0, standard_beats_hold=sm["net"]>hd["net"],
            standard_without_best_beats_both=sm["net_without_best"]>max(0,hd["net"]),
            stress_profitable=stats_rows["stress_sma"]["net"]>0,
            standard_and_stress_positive_each_period=all(x["positive_mark_each_period"] for x in data["cases"].values()),
            hundred_closed=sm["closed"]>=100,
            hundred_each_period=all(x["sales"]>=100 for x in data["cases"]["standard"]["sma"]["yearly"]),
            complete=True, fits_prior_reference=not sm["below_min_buys"] and not sm["below_min_sales"],
            executable_minimum_verified=False, unseen_evidence=False, multiple_independent_markets=False)
    assert data["checks"] == expected and data["passes"] == all(expected.values())
    return expected


def verify_placements(aggregates, placements):
    doc = json.loads((TEAM / "random_control/Summary.json").read_text())
    assert len(doc["results"]) == len(aggregates)
    for result in doc["results"]:
        case, mode = result["case"],result["mode"]
        chosen = [x for x in placements if (x["case"],x["mode"]) == (case,mode)]
        ref = aggregates[case+"_"+mode]
        assert result["baseline"] == chosen[0]
        assert result["included"] == ref["included"] and result["rejected_seam"] == ref["excluded"]
        assert result["net"] == dict(min=ref["minimum"],median=ref["median"],max=ref["maximum"])
        assert result["strictly_higher"] == ref["at_least"] - ref["ties"]
        assert result["strictly_lower"] == ref["included"] - ref["at_least"]
        assert result["ties"] == ref["ties"] and result["at_least"] == ref["at_least"]
        assert result["fraction_at_least"] == ref["share"] and result["profitable_shifts"] == ref["profitable"]
        assert result["offsets_with_truncations"] == ref["truncated_paths"]
        for field, span, middle in (("realized_days","exposure_range","median_days"), ("overlap_days","overlap_range","median_overlap")):
            assert result[field] == dict(min=ref[span][0],median=ref[middle],max=ref[span][1])
        for field,value in result["totals"].items():
            assert value == sum(x[field] for x in chosen if x["status"]=="included")


def main():
    allbars = prices()
    bars, signal = allbars[WARM:], signals(allbars)
    result = dict(unit="microdollars", warm_up_days=WARM, scored_days=COUNT,
                  original=original(bars, signal), challenge_passes=challenges())
    cases, summaries, daily, trades, periods = {}, {}, [], [], []
    for case in TERMS:
        for rule in ("sma","hold"):
            account = series(bars, signal, case, rule)
            cases[case, rule] = account
            summaries[case+"_"+rule] = stats(bars,case,rule,account)
            periods += annual_and_monthly(bars,case,rule,account)
            d, t = trading_rows(bars,rule,case,account)
            daily += d
            trades += t
    fees = {**TERMS, "zero":(0,0), "standard_bp_stress_fixed":(20,6200),
            "stress_bp_standard_fixed":(50,3100)}
    ledger, expense = [], {}
    for name, terms in fees.items():
        for rule in ("sma", "hold"):
            rows, summary = cost_ledger(bars,cases["standard",rule][0],rule,name,terms)
            ledger.extend(rows)
            expense[name, rule] = summary
    placements, aggregates, attempts = controls(bars, cases)
    result.update(continuous=summaries, controls=aggregates, expenses={k+"_"+r:v for (k,r),v in expense.items()},
                  years=[r for r in periods if len(r["period"])==4])
    tables = {"common_clock/Daily.csv":daily, "common_clock/Trades.csv":trades, "Periods.csv":periods,
              "fee_referee/Trades.csv":ledger,"random_control/Placements.csv":placements,
              "random_control/Attempts.csv":attempts}
    result["exact_csv_checks"] = {k: match_table(k,v) for k,v in tables.items()}
    result["gates"] = verify_team_summary(TEAM, summaries, periods, trades, daily)
    verify_placements(aggregates, placements)
    published = json.loads((TEAM / "common_clock/Summary.json").read_text())
    assert len(published["windows"])==4
    for windows in published["windows"]:
        case, rule = windows["case"], windows["rule"]
        row = summaries[case+"_"+rule].copy()
        z = [x for x in daily if (x["case"],x["rule"]) == (case, rule)]
        row.update(all_principals=row["buys"]*SIZE, down_while_flat=sum(x["down_flat"] for x in z),
            min_available_after_reserve=min(x["free_cash"] for x in z), missing_days=0,open_final_lots=0,
            overlapping_lots=0, proceeds_after_both_charges=row["buys"]*SIZE+row["net"],
            raw_sale_total=row["buys"]*SIZE+row["gross"], shortfall_to_100_sales=100-row["closed"],
            stop_supersedes_down=sum(x["signal"]=="down" and x["exit"] in ("stop","gap") for x in z),
            up_while_held=row.pop("blocked"))
        if rule == "hold":
            row.pop("shortfall_to_100_sales")
        assert windows==row, [(k,windows.get(k),row.get(k)) for k in set(row)|set(windows) if windows.get(k)!=row.get(k)]
    costs = json.loads((TEAM / "fee_referee/Costs.json").read_text())["cases"]
    for (k,r), report in expense.items():
        claimed = costs[k][r]
        assert (costs[k]["bp_per_side"],costs[k]["fixed_per_side"]) == fees[k]
        assert all(report[f] == claimed[f] for f in set(report)&set(claimed))
        assert claimed["exits"] == summaries["standard_"+r]["exits"]
        if r=="sma":
            for year, group in claimed["by_exit_year"].items():
                subset = [t for t in cases["standard",r][0] if bars[t.end].day.startswith(year)]
                check = cost_ledger(bars,subset,r,k,fees[k])[1]
                assert all(check[f]==v for f,v in group.items())
    result.update(verified=True, sale_shortfall=100-summaries["standard_sma"]["closed"],
        passes=all(result["gates"].values()), independent_assets=1, unseen_observations=0)
    write_json("Verification.json",result)
    files = [*tables, "Summary.json", "common_clock/Summary.json", "random_control/Summary.json",
             "fee_referee/Costs.json", "Plan.md", "Freeze.json", "replication_critic/independent.py",
             "replication_critic/Verification.json"]
    write_json("Receipt.json",dict(freeze=FREEZE,verified=True,relative_to="replication20",
               version=sys.version.split()[0],files={p:digest(TEAM / p) for p in files}))
    print(json.dumps(dict(csv=result["exact_csv_checks"],controls=aggregates,
                     challenges=len(result["challenge_passes"]),passes=result["passes"]),indent=2))


if __name__ == "__main__":
    if sys.argv[1:] not in (["record"], ["check"]):
        raise SystemExit("Choose record or check.")
    main()
