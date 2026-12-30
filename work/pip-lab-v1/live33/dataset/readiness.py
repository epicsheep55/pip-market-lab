"""PIP-468. Check already exposed hourly keys and fields without pricing orders."""
from csv import reader
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from runpy import run_path

BASE = Path(__file__).resolve().parent
LAB = BASE.parents[1]
RECOVERY = "progress50/ideas/round59/recovery/Hours.csv"
DELTA = "progress50/robustness/round61/extension/Delta.csv"
DIAGONAL = "relay128/ideas/recovery/Hours.csv"
SCHEDULE = "relay128/ideas/breadth/Schedule.csv"
PINS = {
    RECOVERY: "b3bbd9bd15aaee94d78063784a79958e4702e1e2efed506874f421a28e6b4234",
    DELTA: "b08f467bd44bd75a0ccd986052cdbe4cf871bb6dcc6989763e24d9e44cc03171",
    DIAGONAL: "3869af42d03446fcc3bc76532d7adb662d3731cb332db294e83d3c42816e1081",
    SCHEDULE: "f194086a83480e943a079bb411b6e233962528cc6c8618a206c40de0d74fa53c",
}
START = "2025-08-01T00:00Z"
END = "2026-12-01T00:00Z"
FEEDS = ("kucoin", "binance")
COINS = ("BNB","BTC","ETH","SOL","TAO","XRP","ZEC")
HEADER = "feed,symbol,hour,open,low,close"


def require(ok, why):
    if not ok:
        raise ValueError(why)


def table(source):
    with (LAB / source).open("rb") as f:
        raw = f.read(3_000_000)
    require(len(raw) < 3_000_000 and sha256(raw).hexdigest() == PINS[source], source)
    records = reader(StringIO(raw.decode("ascii")), strict=True)
    require(next(records) == HEADER.split(","), "hourly schema")
    data = {}
    for feed, coin, stamp, opening, low, close in records:
        require(feed in FEEDS and coin in COINS and START <= stamp < END
                and stamp.endswith(":00Z") and len(stamp) == 17, "invalid identity")
        key = (feed, coin, stamp)
        require(key not in data, "repeated hour")
        a, b, c = map(Decimal, (opening, low, close))
        require(all(x.is_finite() and x > 0 for x in (a,b,c)) and b <= min(a,c), "invalid OLC")
        data[key] = (a,b,c)
    return data


def fingerprint(keys):
    wire = "".join(",".join(row) + "\n" for row in sorted(keys))
    return sha256(wire.encode("utf-8")).hexdigest()


def tally(keys, original, extension):
    recovery = len(keys & original.keys())
    delta = len(keys & extension.keys())
    missing = len(keys) - recovery - delta
    require(missing == 0, "incomplete path")
    return {"keys": len(keys), "sha256": fingerprint(keys), "recovery": recovery,
            "delta": delta, "missing": missing, "full_olc_fields": 3 * len(keys)}


def check():
    coverage = run_path(str(BASE / "coverage/check.py"))
    require(coverage["SOURCE"] == SCHEDULE and coverage["SHA"] == PINS[SCHEDULE], "signal pin")
    demand, totals = coverage["expand"]()
    primary, extra, baseline = (table(name) for name in (RECOVERY, DELTA, DIAGONAL))
    require((len(primary), len(extra), len(baseline)) == (42792,7832,32018), "source shape")
    require(primary.keys().isdisjoint(extra), "overlap across supplied files")
    require(all(primary.get(k) == v for k,v in baseline.items()), "diagonal OLC changed")
    cases, unions, diagonal = {}, {}, set()
    last = set()
    for window in ("full", "restart"):
        union = set()
        for s in FEEDS:
            d, count = demand[s, window], totals[s, window]
            keys = [(asset, datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%MZ"))
                    for asset, t in d]
            for execution in FEEDS:
                exact = {(execution, asset, stamp) for asset, stamp in keys}
                case = tally(exact, primary, extra)
                case.update({"in_horizon":count["eligible"], "excluded_late":count["late"],
                             "named":count["named"]})
                cases["|".join((s,execution,window))] = case
                union.update(exact)
                if s == execution and window == "full":
                    diagonal.update(exact)
        if window == "restart":
            require(union < last, "new restart data")
        unions[window] = tally(union, primary, extra)
        last = union
    require(diagonal == baseline.keys(), "PIP-440 diagonal coverage mismatch")
    require([unions[x]["keys"] for x in ("full","restart")] == [37920,10288], "union mismatch")
    require([unions[x]["delta"] for x in ("full","restart")] == [5200,1702], "extension mismatch")
    return {"task":"PIP-468", "status":"READY_FOR_OFFLINE_DIAGNOSTIC_ONLY",
            "scope":"PIP-440 frozen nomination and duration. No order pricing or new observations.",
            "signal_source":SCHEDULE, "signal_sha256":PINS[SCHEDULE],
            "source_sha256":{k:PINS[k] for k in (RECOVERY,DELTA)}, "header":HEADER,
            "source_rows":{RECOVERY:len(primary),DELTA:len(extra)},
            "diagonal_reference":DIAGONAL, "diagonal_sha256":PINS[DIAGONAL],
            "diagonal_matching_rows":len(diagonal), "diagonal_olc_disagreements":0,
            "source_intersection":0,"missing":0,"invalid":0,
            "end_exclusive_utc":END, "role":"All OLC at D-1 and D+1 through D+1+H inclusive",
            "key_format":"Distinct sorted UTF-8 execution,symbol,YYYY-MM-DDTHH:00Z with LF per line and no header",
            "case_order":"signal|execution|window", "cases":cases, "union":unions,
            "new_restart_keys":0, "fresh_sales":0, "live_authority":False}


if __name__ == "__main__":
    report = check()
    require(report == json.loads((BASE / "Ready.json").read_text("utf-8")), "receipt drift")
    print("PIP-468 | 37,920 distinct full keys | 5,200 recovered | 0 missing")
