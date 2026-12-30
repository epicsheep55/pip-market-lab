"""PIP-468. Preserve the initial crossed-calendar failure. No pricing."""
import csv
from collections import defaultdict
from datetime import datetime, timedelta, UTC
from decimal import Decimal
from hashlib import sha256
import io
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PLAN = "relay128/ideas/breadth/Schedule.csv"
SHORT = "progress50/ideas/round47/critic/Hours.csv"
LONG = "progress50/ideas/round59/recovery/Hours.csv"
COPY = "progress50/ideas/round59/critic/Hours.csv"
PINS = {
    PLAN: "f194086a83480e943a079bb411b6e233962528cc6c8618a206c40de0d74fa53c",
    SHORT: "75538133b6b2a8f9986de16a277a78515bcd4b953b930fc5f29aedfbd4334b57",
    LONG: "b3bbd9bd15aaee94d78063784a79958e4702e1e2efed506874f421a28e6b4234",
    COPY: "655acc0a573aa9814b18744f826cc1b268361eb7f1263b323d695debab304b08",
}
SYMBOLS = set("BNB BTC ETH SOL TAO XRP ZEC".split())
OTHER = {"kucoin": "binance", "binance": "kucoin"}
ORIGIN = datetime(2025, 7, 31, 23, tzinfo=UTC)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def index(utc):
    t = datetime.fromisoformat(utc)
    require(utc.endswith(":00Z") and t.minute == t.second == t.microsecond == 0, "bar clock")
    return (t - ORIGIN) // timedelta(hours=1)


END = index("2026-12-01T00:00Z")
START = {"full": 1, "restart": index("2026-08-01T00:00Z")}


def rows(path, pin, labels):
    data = (ROOT / path).read_bytes()
    require(sha256(data).hexdigest() == pin, path)
    tab = csv.reader(io.StringIO(data.decode("ascii")))
    require(next(tab) == labels.split(","), "header")
    return tab


def extract(path, pin=None):
    result = {}
    for feed, symbol, label, *fields in rows(path, pin or PINS[path], "feed,symbol,hour,open,low,close"):
        key = (feed, symbol, index(label))
        require(feed in OTHER and symbol in SYMBOLS and 0 <= key[2] < END, "identity")
        require(key not in result, "duplicate source key")
        o, l, c = map(Decimal, fields)
        require(all(x.is_finite() for x in (o, l, c)) and 0 < l <= min(o, c), "OLC integrity")
        result[key] = (o, l, c)
    return result


def decisions():
    result = {}
    for f, label, s, n, h in rows(PLAN, PINS[PLAN], "feed,decision,symbol,rising,hours"):
        d = index(label)
        require((f, d) not in result and 0 <= int(n) <= 7, "invalid schedule")
        require((not s and not h) or (s in SYMBOLS and h == ("72" if n == "7" else "24")),
                "duration")
        result[f, d] = (s, int(h) if h else 0)
    require(result.keys() == {(f, d) for f in OTHER for d in range(1, END, 6)}, "calendar")
    return result


def masks(keys):
    result = defaultdict(int)
    for f, s, i in keys:
        result[f, s] |= 1 << i
    return result


def evaluate(calendar, available, source, window, crossed=True):
    execution = OTHER[source] if crossed else source
    requests = defaultdict(int)
    n = late = refs = failed = absent = prev = stop = expiry = 0
    first = None
    for d in range(START[window], END, 6):
        symbol, hold = calendar[source, d]
        if not symbol:
            continue
        if d + hold + 1 >= END:
            late += 1
            continue
        n += 1
        key = (execution, symbol)
        # One bit per UTC hour. Skip D. Stop monitoring ends one hour before expiry.
        close_bit = 1 << (d - 1)
        risk_span = ((1 << hold) - 1) << (d + 1)
        exit_bit = 1 << (d + hold + 1)
        need = close_bit | risk_span | exit_bit
        requests[key] |= need
        refs += need.bit_count()
        holes = need & ~available.get(key, 0)
        if holes:
            failed += 1
            absent += holes.bit_count()
            prev += bool(holes & close_bit)
            stop += (holes & risk_span).bit_count()
            expiry += bool(holes & exit_bit)
            first = first or [symbol, d, hold, holes.bit_count()]
    unique = sum(bits.bit_count() for bits in requests.values())
    missing = sum((bits & ~available.get(k, 0)).bit_count() for k, bits in requests.items())
    require(absent == prev + stop + expiry, "accounting")
    return dict(in_time=n, late=late, hourly_references=refs, distinct=unique, missing=missing,
                affected=failed, prior_close_missing=prev, stop_mark_references_missing=stop,
                exit_open_missing=expiry, absent_references=absent, first_failure=first)


def panels(data, calendar, crossed=True):
    available = masks(data)
    return {w: {f: evaluate(calendar, available, f, w, crossed) for f in OTHER} for w in START}


def check():
    a, b, c = map(extract, (SHORT, LONG, COPY))
    overlap = a.keys() & b.keys()
    require((len(a), len(b), len(overlap)) == (20126, 42792, 20100), "inputs")
    require(b == c and all(a[k] == b[k] for k in overlap), "conflicting numeric readings")
    results = panels(a.keys() | b.keys(), decisions())
    for w, f, expected in (
        ("full", "kucoin", (636, 15972, 2716, 100, 82, 3166, 80)),
        ("full", "binance", (632, 16046, 2484, 90, 69, 2960, 71)),
        ("restart", "kucoin", (146, 4144, 812, 28, 22, 993, 25)),
        ("restart", "binance", (144, 4306, 890, 26, 23, 1140, 23)),
    ):
        r = results[w][f]
        require((r["in_time"], r["distinct"], r["missing"], r["affected"], r["prior_close_missing"],
                 r["stop_mark_references_missing"], r["exit_open_missing"]) == expected, (w, f))
    require(results["full"]["kucoin"]["first_failure"] ==
            ["XRP", index("2025-08-04T00:00Z"), 72, 74], "XRP witness")
    require(results["full"]["binance"]["first_failure"] ==
            ["TAO", index("2025-08-03T18:00Z"), 72, 74], "TAO witness")
    return dict(by_nomination_feed=results, first_failure_origin_utc=ORIGIN.isoformat(),
                shared_hours=len(overlap), conflicts=0, original_ready=False,
                full_distinct_missing=5200, restart_distinct_missing=1702, sha256=PINS.copy())


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True, indent=2))
