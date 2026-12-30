"""PIP-409 nomination overlaps. No pricing, sale or account results are used."""
from collections import Counter, defaultdict
import csv
from datetime import datetime, timedelta, UTC
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import runpy
import sys

assert sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
assert sys.dont_write_bytecode and __debug__
here = Path(__file__).resolve().parent
root = here.parents[2]
hashes = {}


def pinned(name, expected=None):
    path = root / name
    with path.open("rb") as stream:
        sig = hashlib.file_digest(stream, "sha256").hexdigest()
    if expected:
        assert sig == expected, name
    hashes[name] = sig
    return path


def data(name, expected=None):
    return json.loads(pinned(name, expected).read_bytes())


def save(filename, values, write=False):
    raw = (json.dumps(values, indent=2, sort_keys=True) + "\n").encode()
    if write:
        with (here / filename).open("xb") as out:
            out.write(raw)
    assert (here / filename).read_bytes() == raw
    return hashlib.sha256(raw).hexdigest()


plan = pinned("ideas/round55/Plan.md", "9c33f3bc9fef619382e87f357d2680b1bb15c9903b21d95e933fe5a1fd14ab52")
r49 = data("ideas/round49/Release.json", "8857b09fbea0ccbab1a55954dfa976aec81869ce709bb0861e47a7b805c4d282")["files"]
r51 = data("ideas/round51/Release.json", "9d6234043d1b170e7c9915ef1d93db71996d5ffe5bac1cb1bc709e7db1a9c119")["files"]
pinned("ideas/round49/Plan.md", r49["Plan.md"])
pinned("ideas/round51/Plan.md", r51["Plan.md"])
pinned("ideas/round49/steady/check.py", r49["steady/check.py"])
recent = data("ideas/round49/steady/Check.json", r49["steady/Check.json"])
assert recent["comparisons"] == 392
reused = data("ideas/round51/Freeze.json", r51["Freeze.json"])["inputs"]
for name in ("execution/round51/Contract.md", "execution/round55/Plan.md",
             "costs/round51/Plan.md", "costs/round55/Plan.md",
             "robustness/round51/Scope.md", "robustness/round53/Scope.md",
             "robustness/round55/Scope.md", "evidence/round52/Freeze.md", "evidence/round55/Plan.md"):
    pinned(name)
release = data("ideas/round47/Release.json", "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c")["files"]
pinned("ideas/round47/Plan.md", release["Plan.md"])
pinned("ideas/round47/steady/check.py", release["steady/check.py"])
oldreport = data("ideas/round47/steady/Check.json", release["steady/Check.json"])
assert oldreport["comparisons"] == 384
for name in ("costs/round47/Plan.md", "robustness/round47/Scope.md",
             "costs/round49/Plan.md", "robustness/round49/Scope.md",
             "execution/round47/Plan.md", "execution/round49/Contract.md"):
    pinned(name)
methods = runpy.run_path(str(pinned("ideas/round47/steady/test.py", release["steady/test.py"])))
overlap, stop = methods["overlap"], methods["stop"]
tests = methods["check"]()
current = runpy.run_path(str(pinned("ideas/round49/steady/test.py")))
tests.update(current["check"](methods["synthetic"]))
tests.update(runpy.run_path(str(pinned("ideas/round55/steady/test.py")))["check"]())
assert reused["progress50/ideas/round47/breadth/Choices.csv"] == release["breadth/Choices.csv"]
assert reused["progress50/ideas/round47/critic/Choices.csv"] == release["critic/Choices.csv"]
catalog = data("lookup/Catalog.json")
pinned("lookup/index.py", catalog["checker"])
pinned("preflight/catalog.py", catalog["files"]["preflight/catalog.py"])
registered = {r["label"]: r["signature"] for r in catalog["registry"]
              if r["period"] == "later" and r["dated"]}
assert len(registered) == 35 and sum(r["period"] == "later" for r in catalog["registry"]) == 56
for path in ("source/Plan.md", "feasible/Plan.md", "costs/round45/Plan.md",
             "robustness/round45/Scope.md", "ideas/round45/Owners.md", "ideas/round39/Plan.md"):
    pinned(path)
for family in ("ideas", "costs", "robustness"):
    rules = sorted((root / family).glob("*/rule.py"))
    assert len(rules) == 8
    for rule in rules:
        pinned(rule.relative_to(root).as_posix())
rounds = (25, 27, 29, 31, 35, 37, 41, 43)
for n in rounds:
    pinned(f"ideas/round{n}/Plan.md")
preflight = {"tests": tests, "methods": dict(hashes), "threshold": "20 * shared >= 19 * union",
             "scope": "Historical overlap only. Proposed feeds reported separately."}
prehash = save("Preflight.json", preflight, sys.argv[1:] == ["prepare"])
if sys.argv[1:] in (["prepare"], ["baseline"]):
    print(prehash, tests, len(hashes))
    raise SystemExit(0)

# Only a released proposal with two independently supplied hashes can reach this stage.
pins = json.loads((here / "Pins.json").read_bytes())
receipt = data("ideas/round55/breadth/Receipt.json", pins["Receipt.json"])
for file in ("Choices.csv", "Ranks.csv"):
    assert receipt["files"][file] == pins[file]
    pinned("ideas/round55/critic/" + file, pins[file])
pinned("ideas/round55/breadth/Ranks.csv", pins["Ranks.csv"])
tickers = {"", "BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC"}
feeds = ("kucoin", "binance")
clock = [(datetime(2025, 8, 1, tzinfo=UTC) + timedelta(hours=6*i)).strftime("%Y-%m-%dT%H:%MZ")
         for i in range(2056)]
end = clock.index("2026-12-01T00:00Z")
starts = {"full": 0, "restart": clock.index("2026-08-01T00:00Z")}
assert (end, end - starts["restart"]) == (1948, 488)


def rows(name, expected=None, fields=None):
    with pinned(name, expected).open(encoding="ascii", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader)
        assert len(header) == len(set(header))
        columns = {k: header.index(k) for k in (fields if fields is not None else header)}
        for row in reader:
            assert len(row) == len(header)
            yield {k: row[i] for k, i in columns.items()}


def add(series, key, date, coin, offset=0):
    assert coin in tickers and date == clock[offset+len(series[key])]
    series[key].append(coin)


def events(seq, first=0, offset=0):
    return {(i, s) for i, s in enumerate(seq, offset) if first <= i < end and s}


def nearest(values):
    names = sorted(values)
    return max(names, key=lambda k: Fraction(values[k]["shared"], values[k]["union"]))


new = list(rows("ideas/round55/breadth/Choices.csv", pins["Choices.csv"]))
assert [r["decision"] for r in new] == clock[:end]
assert all(tuple(r) == ("decision", *feeds) and all(r[f] in tickers for f in feeds) for r in new)
# Direct PIP-388 choices represent both fee arms for each of its feeds.
assert release["breadth/Choices.csv"] == release["critic/Choices.csv"]
previous = list(rows("ideas/round47/breadth/Choices.csv", release["breadth/Choices.csv"]))
assert [r["decision"] for r in previous] == clock[:end]
assert all(tuple(r) == ("decision", *feeds) and all(r[f] in tickers for f in feeds) for r in previous)
# Count both PIP-395 schedules. Verify PIP-403 reuses PIP-388 on all dated decisions.
assert r49["breadth/Choices.csv"] == r49["critic/Choices.csv"]
added = list(rows("ideas/round49/breadth/Choices.csv", r49["breadth/Choices.csv"]))
assert [r["decision"] for r in added] == clock[:end]
assert all(tuple(r) == ("decision", *feeds) and all(r[f] in tickers for f in feeds) for r in added)
reuse = defaultdict(list)
for row in rows("ideas/round51/Reviews.csv", r51["Reviews.csv"],
                ("window", "feed", "micro", "decision", "symbol")):
    key = row["window"], row["feed"], row["micro"]
    add(reuse, key, row["decision"], row["symbol"], starts[key[0]])
assert set(reuse) == {(w, f, m) for w in starts for f in feeds for m in ("0", "200")}
for (w, f, m), series in reuse.items():
    assert series == [r[f] for r in previous[starts[w]:]]
prior = defaultdict(list)
for row in rows("Nominations.csv"):
    add(prior, row["rule"], row["decision_utc"], row["symbol"])
for r in rows("support/Choices.csv"):
    if r["period"] == "later":
        for k in ("confirmed", "plurality"):
            add(prior, k, r["decision_utc"], r[k])
for r in rows("support/Availability-choices.csv"):
    if r["period"] == "later":
        add(prior, "blocked/" + r["omitted"].replace("+", "_").lower(), r["decision_utc"], r["symbol"])
assert set(prior) == set(registered)
for k, seq in prior.items():
    assert len(seq) == len(clock)
    assert hashlib.sha256(",".join(seq).encode("ascii")).hexdigest() == registered[k]

files = data("source/Choices.json")["files"]
options = list(rows("source/Options.csv", files["Options.csv"]))
parents = list(rows("source/Picks.csv", files["Picks.csv"]))
assert [r["decision"] for r in options] == [r["decision"] for r in parents] == clock[:end]
assert [r["kucoin"] for r in parents] == prior["plurality"][:end]
assert len(options[0]) == 10
for k in tuple(options[0])[1:]:
    for r in options:
        add(prior, "binance/" + k, r["decision"], r[k])
assert len(prior) == 44

# Read nomination columns only, never the funding decision, settlement or return.
history = defaultdict(list)
for group in ("source", "feasible", *(f"ideas/round{n}" for n in rounds)):
    published = data(group + ("/Release.json" if group.startswith("ideas/") else "/Receipt.json"))["files"]
    if group == "source":
        keys = ("window", "signal", "execution", "mode", "micro")
    elif group == "feasible":
        keys = ("period", "mode", "micro")
    else:
        keys = ("window", "feed", "micro")
    for r in rows(group + "/Reviews.csv", published["Reviews.csv"], (*keys, "decision", "symbol")):
        if r.get("period") == "early":
            continue
        w = r.get("window") or {"later": "full", "recent": "restart"}[r["period"]]
        key = (w, group, *(r[k] for k in keys[1:]))
        add(history, key, r["decision"], r["symbol"], starts[w])
assert Counter(k[0] for k in history) == {"full": 52, "restart": 52}
for key, seq in history.items():
    assert len(seq) + starts[key[0]] == (len(clock) if key[1] == "feasible" else end)
    if key[1] in ("source", "ideas/round25", "ideas/round35", "ideas/round43"):
        assert seq == [r[key[2]] for r in parents[starts[key[0]]:]]

report = {"preflight": prehash, "inputs": hashes, "catalog_dated": 35, "digest_only": 21,
          "binance_components": 9, "historical_records": len(history), "comparisons": 0,
          "previous_feeds": 2 * len(feeds), "windows": {}, "reject_95": False}
for w, first in starts.items():
    proposal = {f: events([r[f] for r in new], first) for f in feeds}
    assert all(proposal.values()), "Empty proposal cannot establish novelty"
    result = {"dates": end-first, "between_feeds": overlap(*proposal.values())}
    candidates = {"catalog/" + k: events(seq, first) for k, seq in prior.items()}
    candidates.update({"|".join(k[1:]): events(seq, first, first)
                       for k, seq in history.items() if k[0] == w})
    assert len(candidates) == 96
    for f in feeds:
        assert set(candidates) == set(oldreport["windows"][w][f]["comparisons"])
    for f in feeds:
        earlier = events([r[f] for r in previous], first)
        assert len(earlier) == oldreport["windows"][w][f]["nominations"]
        candidates["ideas/round47|" + f] = earlier
    assert len(candidates) == 98
    for f in feeds:
        assert set(candidates) == set(recent["windows"][w][f]["comparisons"])
    for f in feeds:
        newer = events([r[f] for r in added], first)
        assert len(newer) == recent["windows"][w][f]["nominations"]
        candidates["ideas/round49|" + f] = newer
    assert len(candidates) == 100
    for f, goal in proposal.items():
        matches = {k: overlap(goal, v) for k, v in candidates.items()}
        label = nearest(matches)
        result[f] = {"nominations": len(goal), "closest": label, "ratio": matches[label],
                     "near": [k for k in matches if matches[k]["near"]], "comparisons": matches}
        report["reject_95"] |= stop(matches.values())
        report["comparisons"] += len(matches)
    report["windows"][w] = result
assert report["comparisons"] == 400
for name, digest in recent["inputs"].items():
    if name != "ideas/round49/breadth/Receipt.json":
        assert hashes[name] == digest, name
for name, digest in oldreport["inputs"].items():
    if not name.startswith("ideas/round47/"):
        assert hashes[name] == digest, name
assert sys.argv[1:] in ([], ["save"])
print(save("Check.json", report, bool(sys.argv[1:])))
for w, vals in report["windows"].items():
    print(w, vals["between_feeds"])
    for f in feeds:
        print(f, {k: v for k, v in vals[f].items() if k != "comparisons"})
if report["reject_95"]:
    raise SystemExit("Stop before pricing. Historical overlap reached 95%.")
