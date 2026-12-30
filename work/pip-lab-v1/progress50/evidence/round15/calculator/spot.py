"""Only the chronological endpoints of each venue, charge and outcome stratum are repriced."""
import csv
import json
import math
import struct
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal as D

import calculate as c
from calculate import digest, require

OFFSETS = (-1, *range(1, 26))


def epoch(stamp):
    return int(datetime.fromisoformat(stamp).timestamp())


def read_sparse(sample):
    requested = defaultdict(set)
    for raw in sample.values():
        t = epoch(raw["decision"])
        requested[raw["venue"], raw["symbol"]].update(t + h * 3600 for h in OFFSETS)
    points = {}
    meta = c.LAB / "inputs/majors.json"
    archive = c.LAB / "inputs/majors.bin"
    require(digest(meta) == "1ad74670e29771cdcafae4ba828b389dac7309f3ef3a6da488ef2c6c653cbe32", "early metadata")
    data = json.loads(meta.read_bytes())
    require(digest(archive) == data["sha"] and data["symbols"] == [s + "USDT" for s in c.TICKERS], "early prices")
    record = struct.Struct("<7d")
    with archive.open("rb") as f:
        for (venue, symbol), moments in requested.items():
            if venue != "early":
                continue
            for t in moments:
                idx, remainder = divmod(t - data["start"], 3600)
                require(remainder == 0 and 0 <= idx < data["hours"], "early clock")
                f.seek((c.TICKERS.index(symbol) * data["hours"] + idx) * record.size)
                raw = record.unpack(f.read(record.size))
                op, hi, low, close, volume, count, taker = raw
                require(all(map(math.isfinite, raw)) and 0 < low <= min(op, close) <= max(op, close) <= hi
                        and 0 <= taker <= volume and count > 0 and volume > 0, "early bar")
                points[venue, symbol, t] = c.Bar(D(str(op)), D(str(low)), D(str(close)))
    ref = c.OLD / "Source.json"
    require(digest(ref) == c.PINS["Source.json"], "later archive manifest")
    expected = json.loads(ref.read_bytes())["sha256"]
    for (venue, symbol), moments in requested.items():
        if venue != "later":
            continue
        path = c.LAB / "venue_public" / (symbol + ".csv")
        require(digest(path) == expected[symbol], "later file")
        with path.open(encoding="ascii", newline="") as stream:
            rows = csv.reader(stream, strict=True)
            require(next(rows) == "epoch open high low close volume turnover".split(), "later schema")
            for row in rows:
                t = int(row[0])
                if t in moments:
                    op, hi, low, close, vol, turnover = map(D, row[1:])
                    require(0 < low <= min(op, close) <= max(op, close) <= hi and min(vol, turnover) > 0,
                            "later bar")
                    require((venue, symbol, t) not in points, "duplicate later bar")
                    points[venue, symbol, t] = c.Bar(op, low, close)
    require(len(points) == sum(map(len, requested.values())), "missing audit price")
    return points


def check(sample, specs):
    points = read_sparse(sample)
    checks = []
    done = set()
    for (venue, fee, category, edge), row in sorted(sample.items()):
        s, d = row["symbol"], row["decision"]
        key = venue, fee, d, s
        if key in done:
            continue
        done.add(key)
        t = epoch(d)
        series = {h: points[venue, s, t + h * 3600] for h in OFFSETS}
        fixed = D(fee) / 1000000
        rule = specs[s]
        previous = c.size(rule, series[-1].close, D(8), fixed)
        order = c.size(rule, series[1].opening, D(8), fixed) if previous else None
        status = "close" if not previous else "open" if not order else "ok"
        require(status == row["status"], f"spot entry check {key}")
        price_net = ""
        if order:
            trade = c.liquidate(series, rule, 0, s, order, fixed, D(8), None)
            require(trade is not None and trade.reason == row["reason"], f"spot sale {key}")
            for field in ("entry", "exit"):
                expected = datetime.fromtimestamp(t + 3600 * getattr(trade, field), timezone.utc)
                require(expected.strftime("%Y-%m-%dT%H:%MZ") == row[field], f"spot timing {key}")
            ref = series[trade.exit].opening
            if trade.reason == "stop":
                ref = min(ref, D(".85") * trade.buy)
            gross = trade.units * (ref - series[1].opening)
            reconstructed = trade.units, trade.buy, trade.sale, trade.debit, trade.credit, trade.net, gross
            reported = tuple(D(row[k]) for k in ("units", "buy", "sell", "debit", "credit", "net", "gross"))
            require(reconstructed == reported, f"spot prices and gross {key}")
            price_net = format(trade.net.normalize(), "f")
        checks.append(dict(venue=venue, micro=fee, decision=d, symbol=s, category=category, edge=edge,
                           prior_close=series[-1].close, entry_open=series[1].opening, checked_net=price_net,
                           status=status, verified=1))
    return checks, len(points)
