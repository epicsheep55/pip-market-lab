"""Reconstruct weekly nominations only. No scoring or project modules."""
from array import array
from collections import Counter
import csv
from datetime import datetime, UTC
import hashlib
from itertools import pairwise
import json
from math import fsum, isfinite, sqrt
from pathlib import Path
import sys

assert __debug__ and sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode
ROOT = Path(__file__).resolve().parents[3]
RULE = "robustness/omit_jump"
KEY = "full|ZEC|" + RULE
NAMES = tuple("BNB BTC ETH SOL TAO XRP ZEC".split())
START = int(datetime(2025, 8, 1, tzinfo=UTC).timestamp())
STOP = int(datetime(2026, 12, 28, tzinfo=UTC).timestamp())
HOUR = 3600


def verified(path, wanted):
    with path.open("rb") as stream:
        assert hashlib.file_digest(stream, "sha256").hexdigest() == wanted, path.name
    return path


def read_closes(symbol, pin):
    path = verified(ROOT.parent / "venue_public" / (symbol + ".csv"), pin)
    data = array("d")
    with path.open(encoding="ascii", newline="") as file:
        reader = csv.reader(file)
        header = next(reader)
        assert (header[0], header[4]) == ("epoch", "close")
        for fields in reader:
            assert int(fields[0]) == START + (len(data) - 168) * HOUR
            x = float(fields[4])
            assert x > 0 and isfinite(x)
            data.append(x)
    assert len(data) == (STOP - START) // HOUR + 168
    return data


def choose(data, names):
    daily = {s: data[s][167] / data[s][143] - 1 for s in names}
    advances = sum(v > 0 for v in daily.values())
    if advances * 5 >= 3 * len(names):
        eligible = [s for s in names if daily[s] > 0 and data[s][167] / data[s][161] > 1]
        return max(eligible, key=daily.get, default="")
    if advances * 5 > 2 * len(names):
        return ""
    scores = {}
    for s in names:
        day = data[s][144:]
        steps = [b - a for a, b in pairwise(day[-15:])]
        span = sum(abs(x) for x in steps)
        if not span or sum(x for x in steps if x > 0) / span >= 0.4:
            continue
        center = fsum(day) / 24
        sigma = sqrt(fsum((p - center)**2 for p in day) / 24)
        if sigma:
            z = (day[-1] - center) / sigma
            if z < -1.75:
                scores[s] = z
    return min(scores, key=scores.get, default="")


def weekly(data, name):
    if not name:
        return ""
    path = data[name]
    ratio = path[167] / path[0]
    return name if all(b / a < ratio for a, b in pairwise(path)) else ""


def main():
    info = json.loads(verified(ROOT / "Nominated.json",
        "76892f4d642fb866817a256cc2cdbb4511dd393448bf107dd4ba3d2a7616e0fe").read_text())
    receipt = json.loads(verified(ROOT / "leaveout" / "Receipt.json",
        "b6c5d7dd72ed057a6ca3e0969885be7db2c065b8831b7b8d4d836db4af57b2aa").read_text())
    close = {s: read_closes(s, info["archive"][s]) for s in NAMES}
    with verified(ROOT / "Nominations.csv", info["source"]).open(encoding="ascii", newline="") as stream:
        expected = [(stamp, symbol) for rule, stamp, symbol in csv.reader(stream) if rule == RULE]
    dates = range(START, STOP, 6 * HOUR)
    assert len(expected) == len(dates) == info["times"] == 2056
    excluded, changes, new_picks = [], Counter(), Counter()
    for d, (stamp, saved) in zip(dates, expected, strict=True):
        assert datetime.fromtimestamp(d, UTC).strftime("%Y-%m-%dT%H:%MZ") == stamp
        index = (d - START) // HOUR
        past = {s: close[s][index:index+168] for s in NAMES}
        raw = choose(past, NAMES)
        old = weekly(past, raw)
        assert old == saved, (stamp, old, saved)
        revised = choose(past, NAMES[:-1])
        assert revised != "ZEC"
        new = weekly(past, revised)
        excluded.append(new)
        before = "empty" if not old else ("ZEC" if old == "ZEC" else "other")
        after = "empty" if not new else ("same" if old == new else "other")
        changes[before, after] += 1
        if not old and new:
            assert raw in ("", "ZEC")
            new_picks["ZEC rejected" if raw else "no raw candidate"] += 1
    digest = hashlib.sha256(",".join(excluded).encode("ascii")).hexdigest()
    assert digest == receipt["assignments"][KEY]
    assert sum(bool(s) for _, s in expected) == info["nonempty"][RULE]
    assert sum(bool(s) for s in excluded) == receipt["nonempty"][KEY]
    assert sum(new_picks.values()) == changes["empty", "other"]
    print("Weekly reviews", len(dates), "picks", info["nonempty"][RULE], "to", receipt["nonempty"][KEY])
    for a, b in (("ZEC", "other"), ("ZEC", "empty"), ("other", "same"), ("other", "other"),
                 ("other", "empty"), ("empty", "other"), ("empty", "empty")):
        print(a, "to", b, changes[a,b])
    print("Newly filled", dict(new_picks))
    print("Changed", len(dates)-changes["other","same"]-changes["empty","empty"])
    print(KEY, digest)


if __name__ == "__main__":
    main()
