"""Reconcile existing daily sales to the released shared-pick ledgers, without replay."""
from contextlib import redirect_stdout
import csv
from decimal import Decimal as D
from hashlib import file_digest
import io
import json
from pathlib import Path
from runpy import run_path
import sys

here = Path(__file__).resolve().parent
release = here.parent
with redirect_stdout(io.StringIO()) as preflight:
    old = run_path(str(here / "preflight.py"))
assert preflight.getvalue() == (here / "Preflight.csv").read_text(encoding="ascii")
source, keys, picks = old["source"], old["keys"], old["picks"]
pin = "c8e21b3714da34eccfcc7e5788d2e81622e9d60bfa4c807c17596834bdff6dba"
with (release / "Agreement.json").open("rb") as f:
    assert file_digest(f, "sha256").hexdigest() == pin
agreement = json.loads((release / "Agreement.json").read_bytes())
assert set(agreement["files"]) == {"Reviews.csv", "Sales.csv", "Accounts.csv"}
for file, digest in agreement["files"].items():
    with (release / file).open("rb") as f:
        assert file_digest(f, "sha256").hexdigest() == digest


def read(folder, name):
    data = {k: {} for k in keys}
    with (folder / name).open(encoding="ascii", newline="") as stream:
        for r in csv.DictReader(stream):
            if folder == source and (r["mode"] != "daily" or r["signal"] != r["execution"]):
                continue
            key = r["window"], r.get("feed", r.get("signal")), r["micro"]
            t = r.get("decision", "")
            assert t not in data[key]
            data[key][t] = r
    return data


def blocker(ledger, t):
    held = [d for d, sale in ledger.items() if sale["entry"] <= t <= sale["exit"]]
    assert len(held) == 1 and held[0] < t
    return held[0]


original = read(source, "Sales.csv")
shared = read(release, "Sales.csv")
reviews = read(release, "Reviews.csv")
accounts = read(release, "Accounts.csv")
summary = [["window", "feed", "micro", "retained", "single_removed", "single_effect",
            "conflict_removed", "conflict_effect", "displaced", "displaced_effect",
            "added", "added_effect", "direct_effect", "timing_effect", "total_effect"]]
changes = [["window", "feed", "micro", "decision", "symbol", "group", "old_status",
            "shared_status", "blocking_decision", "blocking_symbol", "net_change"]]
for k in keys:
    w, feed, fee = k
    other = "kucoin" if feed == "binance" else "binance"
    a, b = original[k], shared[k]
    rec = accounts[k][""]
    assert rec["missing"] == rec["unresolved"] == "0"
    assert list(reviews[k]) == old["times"][w] and set(a) == old["sales"][k]
    for t, r in reviews[k].items():
        common = picks[t][feed] if picks[t][feed] == picks[t][other] else ""
        assert r["symbol"] == common and (r["status"] == "bought") == (t in b)
        if t in b:
            assert b[t]["symbol"] == common and common
    for ledger, target in ((a, "control"), (b, "cash")):
        assert D(8) + sum(D(s["net"]) for s in ledger.values()) == D(rec[target])
        for s in ledger.values():
            assert D(s["credit"]) - D(s["debit"]) == D(s["net"])
    kept = a.keys() & b.keys()
    for t in kept:
        for field in ("symbol", "entry", "exit", "reason", "units", "debit", "credit", "net"):
            assert a[t][field] == b[t][field], (k, t, field)
    effects = {name: [] for name in ("single", "conflict", "displaced", "added")}
    for t in sorted(a.keys() ^ b.keys()):
        before, after = old["reviews"][k][t], reviews[k][t]["status"]
        occupied = owner = ""
        coin, peer = picks[t][feed], picks[t][other]
        if t in a:
            effect = -D(a[t]["net"])
            if coin != peer:
                assert after == "blank"
                group = "conflict" if peer else "single"
            else:
                assert after == "busy"
                group, occupied = "displaced", blocker(b, t)
                assert occupied not in a
                owner = b[occupied]["symbol"]
        else:
            assert before == "busy" and coin == peer and coin
            group, occupied = "added", blocker(a, t)
            assert occupied not in b
            owner = a[occupied]["symbol"]
            effect = D(b[t]["net"])
        effects[group].append(effect)
        changes.append([*k, t, coin, group, before, after, occupied, owner, effect])
    direct = sum(effects["single"] + effects["conflict"], D(0))
    timing = sum(effects["displaced"] + effects["added"], D(0))
    check = agreement["comparisons"]["|".join(k)]
    assert len(kept) == check["common_daily_lots"]
    assert len(effects["single"]) + len(effects["conflict"]) == check["outside_signal"]
    assert len(a) - len(kept) == check["removed"]
    assert len(b) - len(kept) == check["added"]
    assert direct + timing == D(rec["cash"]) - D(rec["control"]) == D(check["delta"])
    summary.append([*k, len(kept), *(n for v in effects.values() for n in (len(v), sum(v, D(0)))),
                    direct, timing, direct + timing])

assert sys.argv[1:] in ([], ["--trace"])
csv.writer(sys.stdout, lineterminator="\n").writerows(changes if sys.argv[1:] else summary)
