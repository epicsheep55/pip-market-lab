"""Verify prior decision schedules, published policies and sale times without scoring."""
from collections import Counter, defaultdict
import csv
from datetime import datetime, timedelta
import hashlib
from itertools import product
import json
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
base = here.parents[2]
sys.path.insert(0, str(base / "lookup"))
import index

hashes = {}


def pinned(path, expected=None):
    with (base / path).open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if expected is not None:
        assert digest == expected, path
    hashes[path] = digest
    return base / path


def manifest(name, expected=None):
    return json.loads(pinned(name, expected).read_bytes())


def read(name, expected=None):
    with pinned(name, expected).open(encoding="ascii", newline="") as source:
        yield from csv.DictReader(source, strict=True)


def hours(t, d):
    delta = datetime.fromisoformat(t) - datetime.fromisoformat(d)
    assert delta % timedelta(hours=1) == timedelta(0)
    return delta // timedelta(hours=1)


catalog = manifest("lookup/Catalog.json")
pinned("lookup/index.py", catalog["checker"])
assert catalog["accounts"] == {"daily": 244, "continuation": 40, "new": 0}
assert len(catalog["registry"]) == 98
parent = [(r["decision_utc"], r["plurality"]) for r in read("support/Choices.csv")
          if r["period"] == "later"]
assert tuple(t for t, _ in parent) == index.c.TIMES["later"]
blob = ("rule,decision_utc,symbol\n" +
        "".join(f"originalvote,{t},{s}\n" for t, s in parent)).encode("ascii")
lookup = {}
for fee, policy in product((0, 200), ("daily", "continuation", "new")):
    result = index.check("later", "all", fee, policy, [blob])["originalvote"]
    assert result["exact"] == ["plurality"]
    assert result["recorded"] == ([] if policy == "new" else ["plurality"])
    lookup[f"{fee}|{policy}"] = result["references"]

signals = manifest("source/Choices.json")
picks = list(read("source/Picks.csv", signals["files"]["Picks.csv"]))
feeds = ("kucoin", "binance")
assert len(picks) == 1948
assert [(r["decision"], r["kucoin"]) for r in picks] == parent[:len(picks)]
assert all(r[f] in index.c.ASSETS | {""} for r in picks for f in feeds)
starts = {"full": 0, "restart": index.c.TIMES["later"].index("2026-08-01T00:00Z")}
calendar = {}
for window, start in starts.items():
    items = picks[start:]
    assert len(items) == signals["overlap"][window]["dates"]
    calendar[window] = {"first": items[0]["decision"], "last": items[-1]["decision"],
                        "dates": len(items), **{f: sum(bool(r[f]) for r in items) for f in feeds}}

proof = manifest("source/Agreement.json")
files = manifest("source/Receipt.json", proof["primary"])["files"]


def key(row):
    return tuple(row[name] for name in ("window", "signal", "execution", "mode", "micro"))


expected = set(product(starts, feeds, feeds, ("daily", "continuation"), ("0", "200")))
accounts = {}
for row in read("source/Accounts.csv", files["Accounts.csv"]):
    k = key(row)
    assert k not in accounts and row["missing"] == row["unresolved"] == "0"
    accounts[k] = int(row["sales"])
assert set(accounts) == expected and len(accounts) == proof["accounts"]

visits = Counter()
purchased = set()
for row in read("source/Reviews.csv", files["Reviews.csv"]):
    k = key(row)
    assert k in expected
    w, feed, _, _, _ = k
    original = picks[starts[w] + visits[k]]
    assert (row["decision"], row["symbol"]) == (original["decision"], original[feed])
    visits[k] += 1
    if row["status"] == "bought":
        purchased.add((k, row["decision"], row["symbol"]))
assert all(visits[k] == calendar[k[0]]["dates"] for k in expected)

offsets = defaultdict(Counter)
sold = Counter()
waiting_stops = set()
for row in read("source/Sales.csv", files["Sales.csv"]):
    k = key(row)
    purchased.remove((k, row["decision"], row["symbol"]))
    assert hours(row["entry"], row["decision"]) == 1
    exit_offset = hours(row["exit"], row["decision"])
    reason = row["reason"]
    assert reason in ("time", "stop")
    if reason == "time":
        assert exit_offset >= 25 and (exit_offset - 25) % 24 == 0
        if k[3] == "daily":
            assert exit_offset == 25
    else:
        assert exit_offset >= 1
    group = "matched" if k[1] == k[2] else "crossed"
    if (group, k[3], reason, exit_offset) == ("matched", "daily", "stop", 7):
        waiting_stops.add((k[1], row["decision"], row["symbol"]))
    offsets[f"{group}|{k[3]}|{reason}"][exit_offset] += 1
    sold[k] += 1
assert not purchased and sold == Counter(accounts)

filtered = {}
for number in (25, 27, 29, 31):
    folder = f"ideas/round{number}"
    known = manifest(f"{folder}/Release.json")["files"]
    pinned(f"{folder}/Plan.md", known["Plan.md"])
    offsets_prior = Counter()
    for row in read(f"{folder}/Sales.csv", known["Sales.csv"]):
        assert hours(row["entry"], row["decision"]) == 1
        assert row["reason"] in ("time", "stop")
        if row["reason"] == "time":
            assert hours(row["exit"], row["decision"]) == 25
        offsets_prior[row["reason"]] += 1
    filtered[number] = dict(offsets_prior)

for path in ("lookup/README.md", "preflight/Catalog.md", "support/Plan.md", "source/Plan.md",
             "continuation/Plan.md", "feasible/Plan.md", "../teams/net_hold/Plan.md",
             "../teams/hold_extension/Protocol.md", "../teams/creative_protect/Plan.md",
             "../Study.md", "robustness/round29/Review.md"):
    pinned(path)

def require_text(name, phrases):
    doc = pinned(name).read_text(encoding="utf-8")
    assert all(phrase in doc for phrase in phrases), name


require_text("../teams/net_hold/Plan.md", ("E+24", "R+7", "E+72", "$0.003100", "$0.006200", "$0.000310"))
require_text("../teams/hold_extension/Protocol.md", ("96 hours after entry", "held name still ranks first"))
require_text("continuation/Plan.md", ("entry +24h", "S−1h", "S−2h", "another 24h"))
require_text("source/Plan.md", ("August 1, 2025", "August 1, 2026", "November 30, 2026",
                                "0 and 200 millionths", "15% stop"))

report = {"lookup_on_parent_only": lookup, "catalog": catalog["accounts"], "calendar": calendar,
          "indexed_length": len(parent), "source_accounts": len(accounts), "source_visits": sum(visits.values()),
          "source_offsets_from_D": {name: dict(c) for name, c in offsets.items()},
          "distinct_feed_decision_coin_daily_stops_at_D7": len(waiting_stops),
          "prior_filtered_daily_rows": filtered, "inputs": hashes}
print(calendar, dict(offsets), filtered, len(waiting_stops))
if sys.argv[1:] == ["baseline"]:
    raise SystemExit(0)
require_text("ideas/round35/Plan.md", ("original plurality picks", "KuCoin and Binance",
              "$0 or $0.0002 per side", "487 days", "122 days", "D+25h", "D+1h",
              "E+5h (D+6h)", "E+6h (D+7h)", "E+7h (D+8h)", "**strictly below**",
              "An exact tie stays", "A stop there overrides", "85%", "E+24h scheduled opening"))
report["design"] = {"entry": 1, "completed_hour_labels": list(range(1, 7)),
                    "assessment": 7, "first_scheduled_sale_if_loss": 8, "ordinary_sale": 25,
                    "stop_through_waiting_hour": True, "fee_millionths_per_side": [0, 200],
                    "timing_origin": "UTC decision D", "reusable_control_accounts": 8}
body = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8")
dest = here / "Check.json"
if sys.argv[1:] == ["save"]:
    with dest.open("xb") as file:
        file.write(body)
else:
    assert not sys.argv[1:]
assert dest.read_bytes() == body
print("Verified", hashlib.sha256(body).hexdigest())
