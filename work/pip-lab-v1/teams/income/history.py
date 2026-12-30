"""Conditional replay of the Core sleeve after a hypothetical Growth wipeout."""
from array import array
from collections import Counter
from dataclasses import asdict
import hashlib
import json
from sys import getsizeof

from funds import (ROOT, CORE, Book, COSTS, POLICIES, STARTS, P, U, WEEK, MINIMUM,
                   offer, require, reserve)
from data import hourly
from replay import Prices, index, timestamp, ETH

PLAN = "ec1d6903f25ff1a532bad892619840e96ed0f3cb7207420420384f5042915535"
ORIGINAL = "ed836f5f14e638fd1cb6619e7d639a82903b12845b2948a74d6a665d25b87ac3"
WINDOWS = dict(full=("2024-08-01", "2026-08-01"), first=("2024-08-01", "2025-08-01"),
               second=("2025-08-01", "2026-08-01"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_sources():
    require(digest(ROOT/"Protocol.md") == PLAN, "protocol changed")
    source = CORE/"results.json"
    require(digest(source) == ORIGINAL, "first round changed")
    originals = json.loads(source.read_bytes())["inputs_sha256"]
    for name in ("ledger.py", "replay.py", "data/manifest.json", "data/hourly.py"):
        require(digest(CORE/name) == originals[name], "source mismatch")
    return {name: digest(ROOT/name) for name in ("Protocol.md", "funds.py", "history.py",
            "run.py", "../core/ledger.py", "../core/replay.py", "../core/data/manifest.json",
            "../core/data/hourly.py", "../curve/Plan.md", "../core/results.json")}


def load():
    """One monthly ZIP at a time. Retain only two eight-byte prices per hour."""
    hashes = json.loads(hourly.MANIFEST.read_bytes())["sha256"]
    op, cl = {}, {}
    for symbol in hourly.SYMBOLS:
        op[symbol], cl[symbol] = array("Q"), array("Q")
        for y, m in hourly.MONTHS:
            path = hourly.ARCHIVE / f"{symbol}-1h-{y:04}-{m:02}.zip"
            raw = path.read_bytes()
            require(digest(path) == hashes[path.name], "source digest mismatch")
            bars, actual = hourly._month(symbol, y, m, raw,
                                          path.with_name(path.name+".CHECKSUM").read_bytes())
            require(hashes[path.name] == actual, "month fingerprint")
            for bar in bars:
                require(bar.ts == hourly.START+3600*len(op[symbol]), "non-contiguous prices")
                op[symbol].append(round(bar.open*P))
                cl[symbol].append(round(bar.close*P))
            del bars
        require(len(op[symbol]) == 18_264, "missing archive rows")
    storage = sum(getsizeof(x) for d in (op, cl) for x in d.values())
    require(storage < 3_000_000, "unexpected price storage")
    return Prices(op, cl), storage


def schedule(prices, window, setting):
    start, finish = map(index, WINDOWS[window])
    tape, recent = {}, []
    first = start + (-start)%WEEK
    for t in range(first, finish-120-setting.delay, WEEK):
        if t > first:
            recent.append((t-WEEK, prices.shadow(t-WEEK, setting)))
        name, buy_eth = prices.signal(t)
        # Reveal a decision's actual price only when its delayed entry is evaluated.
        tape[t] = (name, buy_eth, recent[-4:])
    return tape


def replay(prices, calendar, size, policy, window, cost, strict):
    setting = COSTS[cost]
    start, finish = map(index, WINDOWS[window])
    book = Book(size*U, policy, start-1)
    trace, refused = [], Counter()
    fees = sales = missed_sales = denied = 0
    max_fresh = max_proved = 0
    max_fresh_at = max_proved_at = None
    funded_but_unproved = 0
    checks = []
    actual = None
    mark = book.cleared
    lot = pending = None
    prices_eth = prices.opens[ETH]
    closes = prices.closes[ETH]
    for i in range(start, finish):
        if book.frozen and lot is None:
            break
        if lot is not None and i >= lot.due:
            px = prices_eth[i]
            gross = lot.gross(px)
            if gross < MINIMUM:
                missed_sales += 1
            else:
                net = lot.mark(px, setting) - lot.debit
                fees += setting.fee(gross)
                book.settle(net)
                sales += 1
                trace.append([lot.opened, i, lot.debit, lot.units, gross, net,
                              book.cleared, book.locked, book.eligible])
                if book.eligible > max_fresh:
                    max_fresh, max_fresh_at = book.eligible, timestamp(i)
                mark = book.cleared
                lot = None
        if i in calendar:
            pending = calendar[i] if lot is None else None
        if i-setting.delay in calendar and pending is not None and not book.frozen:
            name, buy_eth, history = pending
            pending = None
            t = i-setting.delay
            price = prices.opens[name][i] if name else None
            choice = book.decision(t, history, price, setting, strict)
            if price and not strict and policy == "limited":
                raw_limit = min(book.eligible//2, 8*U)
                fits = offer(name, i, price, raw_limit, setting) is not None
                if fits and choice.reason in ("shadow", "unproved", "cooldown"):
                    funded_but_unproved += 1
                if choice.reason in ("below_minimum", "unfunded", "candidate") and book.eligible > max_proved:
                    max_proved, max_proved_at = book.eligible, timestamp(i)
                if size == 1_000 and cost == "base" and window == "full":
                    checks.append(dict(time=timestamp(i), signal=name, credit=book.eligible,
                                       max_seed=raw_limit, entry_fits=fits, gate=choice.reason,
                                       shadow=history))
            if choice.reason == "candidate":
                choice = book.commit(t, history, price, setting, strict)
                actual = dict(**asdict(choice), time=timestamp(i), market=name,
                              price_e8=price, shadow=history, observed_surplus=book.free+choice.amount
                              if not choice.principal_taken else choice.amount-choice.principal_taken)
                break
            refused[choice.reason] += 1
            if buy_eth and book.operating:
                lot = offer(ETH, i, prices_eth[i], book.market_budget(strict), setting)
                if lot is None:
                    denied += 1
                else:
                    book.open(lot.debit, strict)
                    fees += lot.fee
                    book.mark(book.cash + lot.mark(prices_eth[i], setting))
        if lot is not None:
            px = closes[i]
            mark = book.cash + lot.mark(px, setting)
            book.mark(mark)
            if px*100 <= lot.price*85 or book.frozen:
                lot.schedule(i+1+setting.delay, "stop_or_halt")
    book.verify()
    require(book.locked >= reserve(book.initial), "decreasing reserve")
    require(not strict or not sales and not actual and not lot, "strict entry impossible")
    support = (actual["eligible"] if actual else book.eligible)
    return dict(start=size*U, policy=policy, scenario=cost, window=window,
                cap="unchanged" if strict else "relaxed", opening=book.opening,
                original_operating=book.operating, peak=book.marked_peak, settled_high=book.h,
                marked_drawdown_pct=round(book.max_dd*100, 6), final_cash=book.cash,
                committed=book.committed, end_mark=mark, locked=book.locked, frozen=book.frozen,
                net_income=book.current, prior_income_in_basis=book.previous, max_credit=max_fresh,
                max_credit_at=max_fresh_at, max_credit_on_proved_signal=max_proved,
                max_proved_at=max_proved_at, affordable_unproved_signals=funded_but_unproved,
                primary_1000_checks=checks,
                pre_commit_credit=support, paid_fees=fees, sales=sales, refused_market=denied,
                denied_sale_hours=missed_sales, outstanding=bool(lot), refusals=dict(refused),
                restart=actual), trace


def grid():
    sources = verify_sources()
    prices, storage = load()
    rows, events = [], {}
    for window in WINDOWS:
        for cost, setting in COSTS.items():
            calendar = schedule(prices, window, setting)
            for size in STARTS:
                for policy in POLICIES:
                    for strict in (True, False):
                        row, trace = replay(prices, calendar, size, policy, window, cost, strict)
                        tag = "/".join((window, cost, str(size), policy, row["cap"]))
                        row["id"] = tag
                        rows.append(row)
                        if trace:
                            events[tag] = trace
    require(len(rows) == 216 and len({r["id"] for r in rows}) == 216, "incomplete grid")
    return dict(money="integer micro-USDT, quantity and price scaled by 100000000",
                source_sha256=sources, archive="../core/data/manifest.json",
                retained_price_bytes=storage, periods=WINDOWS,
                settings={k: asdict(v) for k, v in COSTS.items()}, rows=rows,
                trace_columns=["opened_hour", "sold_hour", "debit", "units", "gross", "net_change",
                               "total_cash", "locked", "eligible"],
                zero_hour_utc="2024-07-01T00:00Z", sales=events)

