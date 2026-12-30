"""PIP-468. Necessity of a second source for the cross_new reference calendar."""
from collections import Counter
import csv
from datetime import datetime, timedelta
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
USES = "live33/ideas/Uses.csv"
ORIGINAL = "progress50/ideas/round59/recovery/Hours.csv"
DELTA = "progress50/robustness/round61/extension/Delta.csv"
PINS = {
    USES: "1c42ec4c15b377aba137272331f8eeb6f7de096e7cf709cdd5227f4e922908de",
    ORIGINAL: "b3bbd9bd15aaee94d78063784a79958e4702e1e2efed506874f421a28e6b4234",
    DELTA: "b08f467bd44bd75a0ccd986052cdbe4cf871bb6dcc6989763e24d9e44cc03171",
}
HOUR = timedelta(hours=1)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def rows(name, fields):
    raw = (ROOT / name).read_bytes()
    require(sha256(raw).hexdigest() == PINS[name], name)
    tab = csv.reader(StringIO(raw.decode("ascii")), strict=True)
    header = next(tab)
    require(len(set(header)) == len(header), "duplicate column")
    selected = tuple(header.index(k) for k in fields)
    for row in tab:
        require(len(row) == len(header), "column count")
        yield tuple(row[i] for i in selected)


def keyset(name, count):
    # Only the three identity columns are projected. No numeric fields.
    keys = {(f, s, datetime.fromisoformat(t))
            for f, s, t in rows(name, ("feed", "symbol", "hour"))}
    require(len(keys) == count, "archive identity count")
    return keys


def summary(appointments, original, delta):
    mandatory = Counter()
    possible = set()
    may_need = 0
    for feed, symbol, d, horizon in appointments:
        close = (feed, symbol, d - HOUR)
        mandatory[close] += 1
        window = {close}
        window.update((feed, symbol, d + i * HOUR) for i in range(1, horizon + 2))
        possible.update(window)
        may_need += not window.isdisjoint(delta)
    require(not (possible - original - delta), "uncovered key")
    require(set(mandatory.values()) == {2}, "unexpected key repetition")
    extra = mandatory.keys() & delta
    baseline = mandatory.keys() & original
    return {
        "appointments": len(appointments),
        "distinct_prior_closes": len(mandatory),
        "delta_prior_close_references": sum(mandatory[k] for k in extra),
        "original_prior_close_references": sum(mandatory[k] for k in baseline),
        "delta_distinct_prior_closes": len(extra),
        "original_distinct_prior_closes": len(baseline),
        "upper_bound_distinct_keys": len(possible),
        "upper_bound_distinct_delta": len(possible & delta),
        "upper_bound_appointments_touching_delta": may_need,
        "uncovered_keys": 0,
    }


def check():
    original, delta = keyset(ORIGINAL, 42792), keyset(DELTA, 7832)
    require(original.isdisjoint(delta), "source collision")
    picks = []
    # Ignore status, capped amount and any eventual purchase or sale.
    fields = ("origin", "signal", "execution", "decision", "symbol", "hours", "micro")
    fees = Counter()
    for origin, signal, feed, d, symbol, hours, micro in rows(USES, fields):
        if origin != "cross_new":
            continue
        require({signal, feed} == {"kucoin", "binance"} and hours in ("24", "72"), "path")
        key = (feed, symbol, datetime.fromisoformat(d), int(hours))
        picks.append(key)
        fees[key, micro] += 1
    require(fees == Counter((key, charge) for key in set(picks) for charge in ("0", "200")),
            "two fee records required for each unique appointment")
    results = {}
    for name, execution, expected in (
        ("all", None, (372, 146, 73, 7340, 2942, 170)),
        ("kucoin_to_binance", "binance", (182, 78, 39, 3528, 1550, 88)),
        ("binance_to_kucoin", "kucoin", (190, 68, 34, 3812, 1392, 82)),
    ):
        subset = [key for key in picks if execution is None or key[0] == execution]
        result = summary(subset, original, delta)
        require(tuple(result[k] for k in (
            "appointments", "delta_prior_close_references", "delta_distinct_prior_closes",
            "upper_bound_distinct_keys", "upper_bound_distinct_delta",
            "upper_bound_appointments_touching_delta")) == expected, name)
        results[name] = result
    return dict(pins=PINS.copy(), scope="cross_new", calendars=results,
                actual_reads_established=False, fresh_sales=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True, indent=2))
