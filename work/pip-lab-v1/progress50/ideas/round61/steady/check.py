"""PIP-433 timing identity. Only method text, signatures and nomination identifiers."""
import ast
import csv
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import sys

assert sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode
assert sys.flags.isolated and sys.flags.no_site and __debug__
here = Path(__file__).resolve().parent
lab = here.parents[3]
pins = {}


def read(name, expected=None):
    path = lab / name
    assert path.resolve() == path and path.is_relative_to(lab)
    raw = path.read_bytes()
    digest = sha256(raw).hexdigest()
    if expected:
        assert digest == expected, name
    pins[name] = digest
    return raw


def method(name, *parts, expected=None):
    text = read(name, expected).decode()
    for part in parts:
        assert part in text, (name, part)
    return text


P = "progress50/"
I = P + "ideas/"
method(I+"round61/Plan.md", "D+49", "D+1 through D+48", "48 hours after entry",
       "Matching PIP-388 choices 100% is required",
       expected="036125ec1be1746d63de685d5a8964c9dd6177da53c6505b16b1fa7bbe98f994")
method(I+"round59/Plan.md", "D+73", "D+1 through D+72", "72 hours after entry",
       "Matching PIP-388 choices 100% is required",
       expected="7bc43ebe0ec380c7698dbd65c1b893549b036ebce1e3bb77609fa4819e6a8a89")
method("Study.md", "12, 24, 48 or 96 hours")
rules = method("engine/rules.py", "ret(72)")
holds, = [ast.literal_eval(n.value) for n in ast.parse(rules).body
          if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "HOLD" for t in n.targets)]
assert len(holds) == 12 and sorted(set(holds)) == [12, 24, 48, 96]
method("engine/sim.py", "h=HOLD[arm-1]")
labels, = [ast.literal_eval(n.value) for n in ast.parse(rules).body
           if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "LABELS" for t in n.targets)]
assert [(i+1, labels[i]) for i,v in enumerate(holds) if v == 48] == [(5, "Established assets")]
assert "a==5 and major and week>0 and r24>=0" in rules
for family in ("price_room", "week_reference", "room_test", "skip_ceiling"):
    method("teams/"+family+"/Plan.md", "12, 24, 48 or 96")
for family in ("solana_range", "step_down"):
    method("teams/"+family+"/Plan.md", "D+49h")
for name in ("teams/step_down_review/Protocol.md", "teams/solana_range_audit/Protocol.md",
             P+"robustness/round41/Scope.md", P+"robustness/round61/Scope.md", P+"costs/round61/Plan.md"):
    method(name)
for name in ("round2/Plan.md", "round2b/Plan.md", "teams/legacy/Plan.md", "teams/core/Protocol.md",
             "teams/later_prices/Plan.md", "teams/creative_friction/Plan.md", "teams/turnover_question/Plan.md",
             P+"source/Plan.md", P+"support/Plan.md", P+"timing/Plan.md", P+"affordable/Plan.md",
             P+"robustness/round29/Scope.md", P+"robustness/round35/Scope.md",
             P+"robustness/round55/Scope.md", P+"robustness/round59/Scope.md",
             P+"costs/round49/Plan.md", P+"costs/round51/Plan.md", P+"costs/round55/Plan.md"):
    method(name)
for n in (15, 25, 27, 29, 31, 35, 37, 39, 41, 43):
    method(I+f"round{n}/Plan.md")
for name in ("duration", "extension_history", "extension_transfer", "low_turnover",
             "hold_extension", "fee_frontier"):
    method("teams/"+name+"/Protocol.md", "96")
method("teams/sibling/Plan.md", "12, 24, 48 or 96 hours")
method("teams/quantity_hold/Plan.md", "E+24")
method("teams/net_hold/Plan.md", "D+25", "E+72", "Maximum eight extensions")
method("teams/net_hold/study.py", "e + 24 <= due <= e + 72")
method(P+"continuation/Plan.md", "entry +24h", "another 24h")
method(P+"continuation/day.py", "when=e+DAY", "estimate<=last")
method(I+"round43/Plan.md", "D+18", "D+49")
method(I+"round35/Plan.md", "D+7h", "D+8h")

catalog = json.loads(read(P+"lookup/Catalog.json",
    "f0c4148b67071fc6071a84005b928ca8712c8c1a4494b09f5c6d4ff68854c044"))
method(P+"lookup/index.py", "exit_rule=='new'", expected=catalog["checker"])
method(P+"lookup/Plan.md", "The new category never returns a prior account.", expected=catalog["protocol"])
first = json.loads(read(P+"preflight/Catalogue.json", catalog["files"]["preflight/Catalogue.json"]))
method(P+"preflight/Catalog.md", "244 distinct account references")
counts = {k: sum(len(row[k]) for row in catalog["registry"]) for k in ("daily", "continuation", "new")}
assert counts == catalog["accounts"] == dict(daily=244, continuation=40, new=0)
assert len(catalog["registry"]) == catalog["schedules"] == 98
assert sum(s["accounts"] for s in first["summary"].values()) == 244
assert sum(s["schedules"] for s in first["summary"].values()) == 98

releases = {
    47: "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c",
    49: "8857b09fbea0ccbab1a55954dfa976aec81869ce709bb0861e47a7b805c4d282",
    51: "9d6234043d1b170e7c9915ef1d93db71996d5ffe5bac1cb1bc709e7db1a9c119",
    55: "4624f644c5a0966e07a5b8e88250743af36d4f34956dd994546eb35e2c8305e6",
    59: "09f63cce64821517ecc59f7d1270107cc8d2c279e23c6274203647d68d0feed3",
    57: "c7cb5c3b4e93bfcfcbb1e558a99aa084860eeace806a7c72d88b8286c6a64fa9",
}
identities = {}
for n, digest in releases.items():
    folder = I + f"round{n}/"
    files = json.loads(read(folder+"Release.json", digest))["files"]
    method(folder+"Plan.md", {51: "D+26", 59: "D+73"}.get(n, "D+25"), expected=files["Plan.md"])
    if n == 59:
        previous = json.loads(read(folder+"steady/Check.json", files["steady/Check.json"]))
        assert previous["protocol"] == "PIP-426" and previous["sale"] == 73
        assert previous["stop_hours"] == [1,72]
        method(folder+"steady/check.py", expected=files["steady/check.py"])
    if n in (51, 59):
        old = json.loads(read(folder+"Freeze.json", files["Freeze.json"]))["inputs"]
        identities[n] = old[I+"round47/breadth/Choices.csv"]
        assert identities[n] == identities[47] == old[I+"round47/critic/Choices.csv"]
        continue
    identities[n] = files["breadth/Choices.csv"]
    raw = read(folder+"breadth/Choices.csv", identities[n])
    assert identities[n] == files["critic/Choices.csv"]
    if n == 47:
        base = list(csv.DictReader(raw.decode("ascii").splitlines()))
assert len(set(identities.values())) == 4
assert {n for n,v in identities.items() if v == identities[47]} == {47, 51, 59}
assert all(pins[name] == val for name,val in previous["prior_methods"].items())

start = datetime(2025, 8, 1, tzinfo=UTC)
end = datetime(2026, 12, 1, tzinfo=UTC)
h = timedelta(hours=1)
assert len(base) == 1948
assert all(row["decision"] == (start+6*i*h).strftime("%Y-%m-%dT%H:%MZ") for i,row in enumerate(base))
assert start+6*len(base)*h == end and start+1460*6*h == datetime(2026, 8, 1, tzinfo=UTC)
windows = {}
for window, first_index in (("full", 0), ("restart", 1460)):
    counts_by_feed = {}
    for feed in ("kucoin", "binance"):
        selected = [start+6*i*h for i,row in enumerate(base) if i>=first_index and row[feed]]
        counts_by_feed[feed] = dict(nominations=len(selected),
            daily_too_late=sum(t+25*h>=end for t in selected),
            two_day_too_late=sum(t+49*h>=end for t in selected),
            three_day_too_late=sum(t+73*h>=end for t in selected))
    windows[window] = counts_by_feed
assert [windows[w][f]["nominations"] for w in windows for f in windows[w]] == [640,635,150,147]
assert len(range(1,49)) == 48 and min(t for t in range(0,96,6) if t>49) == 54
for window, feeds in previous["time_only"].items():
    for feed, values in feeds.items():
        assert all(windows[window][feed][k] == v for k, v in values.items())
record = dict(protocol="PIP-433", prior_methods=pins, earlier_holds=holds, lookup=counts,
              schedules=98, nomination_sha256=identities, time_only=windows,
              intended_nomination_match="PIP-388, both feeds", stop_hours=[1,48], sale=49,
              scope="Methods and review clocks only. No price or account calculation.")
out = (json.dumps(record, indent=2, sort_keys=True)+"\n").encode()
assert sys.argv[1:] in ([], ["save"])
if sys.argv[1:]:
    with (here/"Check.json").open("xb") as stream:
        stream.write(out)
assert (here/"Check.json").read_bytes() == out
print(sha256(out).hexdigest(), len(pins), windows)
