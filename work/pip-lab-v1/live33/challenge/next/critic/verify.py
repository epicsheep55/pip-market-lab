"""PIP-470. Test the assumptions needed to treat booked omission as a replay.

Use only original schedules, reviews and completed transactions. Leave a
newly freed nomination unfilled here. Its actual eligibility and outcome
require the separate chronological replay. No source prices are read.
"""

from collections import defaultdict
import csv
from datetime import datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path

LAB = Path(__file__).resolve().parents[4]
ORIGINAL = "relay128/ideas"
CROSS = "live33/ideas"
PINS = {
    ORIGINAL + "/breadth/Schedule.csv": "f194086a83480e943a079bb411b6e233962528cc6c8618a206c40de0d74fa53c",
    ORIGINAL + "/Reviews.csv": "5dd30e39bbde5016ac1f39d1f66bd89f7f40b93840be47cfeda3f4bb1ab17726",
    ORIGINAL + "/Sales.csv": "ec03c53e758fe0e4b64aa0582836aef7e49e5b9f831968fe38f7ca7926bba40f",
    CROSS + "/Reviews.csv": "6a9d530ef185f7e793a5007279d0b2a74f4611bd6ac4d1be9db1640b11ccbfe0",
    CROSS + "/Sales.csv": "8dfc16e99398660b1169ae42c9a47f1a8448a5fefff9f717b1ae3c96370c66b9",
}
START = {"full": "2025-08-01T00:00Z", "restart": "2026-08-01T00:00Z"}
END = "2026-12-01T00:00Z"
EVENT = "2025-10-08T18:00Z"
NEXT = "2025-10-09T00:00Z"
FEEDS = {"kucoin": "K", "binance": "B"}


def clock(when, h):
    shifted = datetime.fromisoformat(when) + timedelta(hours=h)
    return shifted.strftime("%Y-%m-%dT%H:%MZ")


def rows(name):
    raw = (LAB / name).read_bytes()
    assert sha256(raw).hexdigest() == PINS[name], name
    return csv.DictReader(StringIO(raw.decode("ascii")), strict=True)


def grouped(kind):
    data = defaultdict(list)
    for source in (ORIGINAL, CROSS):
        for r in rows(f"{source}/{kind}.csv"):
            signal, execution = ((r["feed"], r["feed"]) if source == ORIGINAL
                                 else (r["signal"], r["execution"]))
            assert (source == ORIGINAL) == (signal == execution)
            data[r["window"], signal, execution, r["micro"]].append(r)
    return data


def cap(value):
    return min(D(".62"), value / 10)


def released(decision, exit_at, is_nomination):
    return bool(is_nomination and decision <= exit_at)


def synthetic():
    # Test the exit-hour equality separately. No fee or price inference.
    assert released(6, 6, True) and not released(12, 6, True)
    assert not released(6, 6, False)
    assert cap(D("6.20")) == cap(D("6.21")) == D(".62")
    # One indivisible $0.62 debit returns $0.66 in these invented ledgers.
    # A favorable event, an unfavorable event and an occupied review can
    # each make the unchanged-book calculation differ from skipping a trade.
    outputs = {}
    for name, before, event_net, exit_at, expected_gap in (
        ("occupied_through_exit", "8", ".08", 6, ".04"),
        ("winning_event_enabled_later_size", "6.10", ".20", 5, "-.04"),
        ("losing_event_prevented_later_size", "6.30", "-.20", 5, ".04"),
        ("same_cap_and_free", "6.20", ".20", 5, "0"),
    ):
        before, event_net = D(before), D(event_net)
        after = before + event_net
        busy = released(6, exit_at, True)
        originally_funded = not busy and cap(after) >= D(".62")
        newly_funded = cap(before) >= D(".62")
        gain = D(".66") - D(".62")
        booked = after + originally_funded * gain - event_net
        skipped = before + newly_funded * gain
        assert skipped - booked == D(expected_gap)
        outputs[name] = {
            "original_cap": str(cap(after)), "skip_cap": str(cap(before)),
            "busy": busy, "skip_minus_booked": str(skipped - booked),
        }
    return outputs


def inspect(key, ledger, reviews, schedule):
    window, signal, execution, fee = key
    start = START[window]
    bought = {r["decision"]: r for r in ledger}
    assert len(bought) == len(ledger) and list(bought) == sorted(bought)
    assert list(bought) == [r["decision"] for r in reviews if r["status"] == "bought"]
    assert len(reviews) == (1948 if window == "full" else 488)
    assert (EVENT in bought) == (window == "full")
    event = bought.get(EVENT)
    if event:
        assert event["symbol"] == "ZEC" and event["entry"] == clock(EVENT, 1)
        assert schedule[signal, EVENT] == ("ZEC", 72)
        assert (event["exit"], event["reason"]) == (
            ("2025-10-11T19:00Z", "time") if execution == "kucoin"
            else ("2025-10-10T21:00Z", "stop"))
    else:
        assert EVENT < start and NEXT < start

    # Reflect settlement strictly before a later review. The shifted ledger
    # keeps every other original transaction. It is a sensitivity check only.
    cash = shifted = D(8)
    pending = None
    released_rows, nominations = [], []
    later_caps, changed, shifted_balances = [], [], []
    for i, r in enumerate(reviews):
        d = r["decision"]
        assert d == clock(start, i * 6) < END
        symbol, hold = schedule[signal, d]
        assert r["symbol"] == symbol
        if "hours" in r:
            assert int(r["hours"] or 0) == hold
        if pending is not None and pending["exit"] < d:
            cash += D(pending["credit"])
            if pending is not event:
                shifted += D(pending["credit"])
            assert cash == D(pending["settled"])
            pending = None
        if pending is None and event and d > event["exit"]:
            assert shifted == cash - D(event["net"])
            shifted_balances.append(shifted)
        if event and EVENT < d <= event["exit"]:
            assert pending is event
            released_rows.append(d)
            if released(d, event["exit"], symbol):
                assert r["status"] == "busy" and clock(d, hold + 1) < END
                nominations.append([d, symbol, hold, str(cap(shifted))])
        if not symbol:
            assert r["status"] == "blank"
        elif pending is not None:
            assert r["status"] == "busy"
        elif clock(d, hold + 1) >= END:
            assert r["status"] == "late"
        else:
            # Check sizing opportunities including both kinds of refusal,
            # rather than inferring stability from completed purchases alone.
            assert r["status"] in ("bought", "close", "open")
            if event and d > event["exit"]:
                later_caps.append(shifted)
                if cap(cash) != cap(shifted):
                    changed.append(d)
            if r["status"] == "bought":
                pending = bought[d]
                assert pending["symbol"] == symbol and pending["entry"] == clock(d, 1)
                assert pending["entry"] <= pending["exit"] <= clock(d, hold + 1)
                assert D(pending["cap"]) == cap(cash)
                debit = D(pending["debit"])
                assert 0 < debit <= cap(cash)
                assert D(pending["credit"]) - debit == D(pending["net"])
                cash -= debit
                if pending is not event:
                    shifted -= debit
    if pending is not None:
        assert pending["exit"] < END and pending is not event
        cash += D(pending["credit"])
        shifted += D(pending["credit"])
        assert cash == D(pending["settled"])
    assert cash == 8 + sum(D(s["net"]) for s in ledger)
    if event:
        assert shifted == cash - D(event["net"])
        assert len(released_rows) == (12 if execution == "kucoin" else 8)
        assert nominations == [[NEXT, "ZEC", 72, "0.62"]]
        assert later_caps and not changed
        shifted_balances.append(shifted)
    else:
        assert shifted == cash and not (nominations or changed or later_caps)
    return {
        "event_exit": event["exit"] if event else None,
        "released_reviews": len(released_rows), "released_nominations": nominations,
        "later_sizing_checks": len(later_caps), "changed_caps": changed,
        "minimum_before_later_sizing": str(min(later_caps)) if later_caps else None,
        "min_shifted_cash": str(min(shifted_balances)) if shifted_balances else None,
        "unchanged_restart": not bool(event),
        "occupancy_requires_replay": bool(nominations),
    }


def verify():
    schedule = {}
    for r in rows(ORIGINAL + "/breadth/Schedule.csv"):
        k = r["feed"], r["decision"]
        assert k not in schedule
        h = int(r["hours"] or 0)
        assert h == (0 if not r["symbol"] else 72 if int(r["rising"]) == 7 else 24)
        schedule[k] = r["symbol"], h
    assert len(schedule) == 3896
    sales, reviews = grouped("Sales"), grouped("Reviews")
    assert set(sales) == set(reviews) == set(product(START, FEEDS, FEEDS, ("0", "200")))
    paths = {}
    for key in sorted(sales):
        w, s, e, m = key
        paths[f"{w}/{FEEDS[s]}{FEEDS[e]}/{m}"] = inspect(key, sales[key], reviews[key], schedule)
    full = [p for p in paths.values() if not p["unchanged_restart"]]
    total_reviews = sum(p["released_reviews"] for p in full)
    nominations = sum(len(p["released_nominations"]) for p in full)
    later = sum(p["later_sizing_checks"] for p in full)
    changes = sum(len(p["changed_caps"]) for p in full)
    floor = min(D(p["min_shifted_cash"]) for p in full)
    assert (len(full), total_reviews, nominations, later, changes) == (8, 80, 8, 2188, 0)
    assert floor == D("8.412176680529") > D("6.20")
    return {
        "paths": paths, "full_paths": len(full), "restart_paths": len(paths) - len(full),
        "released_reviews": total_reviews, "released_nominations": nominations,
        "later_sizing_checks": later, "changed_caps": changes,
        "min_shifted_cash": str(floor), "synthetic": synthetic(), "fresh_sales": 0,
        "failures": [
            "A freed nonblank review requires a chronological eligibility check.",
            "Any changed cap requires checking the lot and both refusal gates again.",
            "A missing mark or unsettled debit prevents a complete comparison.",
            "The restart must be unchanged because its start follows the event.",
        ],
        "decision": "Booked subtraction alone cannot establish the skipped account outcome.",
    }


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
