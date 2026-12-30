"""Historical record identity and overlap. The caller pins the three CSV files."""
from datetime import datetime, timedelta
from itertools import product
from operator import itemgetter


_feeds = ("kucoin", "binance")
_starts = {"full": datetime(2025, 8, 1), "restart": datetime(2026, 8, 1)}
_stop = datetime(2026, 12, 1)
_keys = set(product(_starts, _feeds, _feeds, ("daily", "continuation"), ("0", "200")))
_base = "window signal execution mode micro"
_key = itemgetter(*_base.split())
_account = set((_base + " sales cash passive no_best no_asset top drawdown positive stops "
                "extensions gross cost no_zec missing unresolved refused_close refused_open").split())
_sale = set((_base + " decision symbol entry exit reason units buy sell debit credit net gross "
             "settled extended cap").split())
_review = set((_base + " decision symbol status used").split())
_assets = set("BNB BTC ETH SOL TAO XRP ZEC".split())
_first = {"first_archive", "first_computed", "first_shared_day"}
_origins = {"blank": {""}, "busy": {""}, "late": {""}, "close": _first, "open": _first,
            "bought": _first | {"exit_archive", "exit_shared"}}


def _group(key):
    return key[0] + ("_matched" if key[1] == key[2] else "_crossed")


def _summary(cases, reviews, sold):
    slots, picks, purchases = set(), set(), set()
    nr = np = ns = 0
    for key in cases:
        slots.update(reviews[key])
        nr += len(reviews[key])
        for time, symbol in reviews[key].items():
            if symbol:
                picks.add((time, symbol))
                np += 1
        purchases.update(sold[key].items())
        ns += len(sold[key])
    return dict(accounts=len(cases), reviews=nr, calendar_slots=len(slots),
                nominated_slots=len({time for time, _ in picks}),
                nonblank_rows=np, distinct_picks=len(picks), repeated_picks=np-len(picks),
                sale_rows=ns, distinct_sold=len(purchases), repeated_sold=ns-len(purchases))


def check(accounts, sales, reviews):
    """Check all historical identifiers. A failure withholds every derived count."""
    result = dict(passed=False, checked=0, fresh=0)

    def fail(reason):
        return dict(result, reason=reason)

    calendars = {w: {(start + timedelta(hours=6*i)).strftime("%Y-%m-%dT%H:%MZ")
                     for i in range((_stop-start).days*4)} for w, start in _starts.items()}
    counts, choices = {}, {}
    records, bought, sold = ({key: {} for key in _keys} for _ in range(3))
    for row in accounts:
        if row.keys() != _account or _key(row) not in _keys:
            return fail("unexpected account schema or historical key")
        key = _key(row)
        if key in counts:
            return fail("duplicate account")
        counts[key] = row["sales"]
        result["checked"] += 1
    if counts.keys() != _keys:
        return fail("incomplete account matrix")
    for row in reviews:
        if row.keys() != _review or _key(row) not in _keys:
            return fail("unexpected review schema or historical key")
        key, t, sym = _key(row), row["decision"], row["symbol"]
        if t not in calendars[key[0]] or t in records[key]:
            return fail("off-calendar or duplicate review")
        if row["used"] not in _origins.get(row["status"], ()):
            return fail("unknown historical review status or origin")
        if (sym != "" and sym not in _assets) or (sym == "") != (row["status"] == "blank"):
            return fail("invalid historical symbol")
        if choices.setdefault((key[1], t), sym) != sym:
            return fail("inconsistent selection on the same source and date")
        records[key][t] = sym
        if row["status"] == "bought":
            bought[key][t] = sym
        result["checked"] += 1
    if any(records[k].keys() != calendars[k[0]] for k in _keys):
        return fail("incomplete historical calendar")
    for row in sales:
        if row.keys() != _sale or _key(row) not in _keys:
            return fail("unexpected sale schema or historical key")
        key, t, sym = _key(row), row["decision"], row["symbol"]
        if t in sold[key] or t not in bought[key] or bought[key][t] != sym:
            return fail("duplicate sale or sale without matching historical purchase")
        try:
            entry, exit_time = (datetime.strptime(row[f], "%Y-%m-%dT%H:%MZ")
                                for f in ("entry", "exit"))
        except (ValueError, TypeError):
            return fail("invalid historical sale date")
        if ((entry - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%MZ") != t
                or not entry <= exit_time < _stop):
            return fail("sale outside historical dates")
        sold[key][t] = sym
        result["checked"] += 1
    if any(sold[k] != bought[k] or counts[k] != str(len(sold[k])) for k in _keys):
        return fail("incomplete historical sales")
    groups = {g: _summary([k for k in _keys if _group(k) == g], records, sold)
              for g in sorted({_group(k) for k in _keys})}
    return dict(result, passed=True, all=_summary(_keys, records, sold), groups=groups)
