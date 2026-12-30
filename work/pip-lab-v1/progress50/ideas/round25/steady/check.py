"""Check schedule identity only. No price series, scoring or simulated orders."""
from pathlib import Path
from hashlib import sha256
import csv
import json
import sys


here = Path(__file__).resolve().parent
base = here.parents[2]
sys.path.insert(0, str(base / "lookup"))
import index


def digest(name):
    return sha256((base / name).read_bytes()).hexdigest()


def rows(name):
    with (base / name).open(encoding="ascii", newline="") as file:
        return list(csv.DictReader(file, strict=True))


def csv_blob(sequence):
    return ("rule,decision_utc,symbol\n" + "".join(
        f"checkparent,{time},{ticker}\n" for time, ticker in sequence
    )).encode("ascii")


sources = rows("source/Picks.csv")
receipt = json.loads((base / "source/Choices.json").read_bytes())
assert digest("source/Picks.csv") == receipt["files"]["Picks.csv"]
parent = [(r["decision_utc"], r["plurality"]) for r in rows("support/Choices.csv")
          if r["period"] == "later"]
times = index.c.TIMES["later"]
assert tuple(t for t, _ in parent) == times and len(times) == 2056
assert len(sources) == 1948 and times[:len(sources)] == tuple(r["decision"] for r in sources)
assert all(row["kucoin"] == parent[i][1] for i, row in enumerate(sources))
assert all(r[f] in index.c.ASSETS | {""} for r in sources for f in ("kucoin", "binance"))
catalog = json.loads((base / "lookup/Catalog.json").read_bytes())
assert catalog["checker"] == digest("lookup/index.py")
db = index.dataset("later", "daily")
known = {r["label"]: r for r in catalog["registry"] if r["period"] == "later"}
assert set(known) == set(db["registry"])
assert all(row["signature"] == db["registry"][key]["fingerprint"] for key, row in known.items())
reports = {}
for fee in (0, 200):
    reply = index.check("later", "all", fee, "daily", [csv_blob(parent)])["checkparent"]
    assert "plurality" in reply["exact"] and "plurality" in reply["recorded"]
    reports[str(fee)] = {k: reply[k] for k in ("exact", "recorded", "references")}
windows = {}
for window, start in (("full", 0), ("restart", times.index("2026-08-01T00:00Z"))):
    finish = len(sources)
    assert finish - start == receipt["overlap"][window]["dates"]
    details = {}
    for feed in ("kucoin", "binance"):
        picks = {(i, sources[i][feed]) for i in range(start, finish) if sources[i][feed]}
        assert len(picks) == receipt["overlap"][window][feed]
        exact = sorted(k for k, v in db["picks"].items()
                       if picks == {(i, s) for i, s in v if start <= i < finish})
        details[feed] = {"nominees": len(picks), "same_dated_subset": exact}
    windows[window] = {"start": times[start], "last": times[finish-1],
                       "dates": finish - start, "feeds": details}
evidence = {
    "scope": "Dated schedule comparisons only. No earlier account matches the new funding rule in the reviewed plans.",
    "catalog_parent_only": reports, "parent_reviews": len(times),
    "later_dated": len(db["picks"]), "later_digest_only": len(known) - len(db["picks"]),
    "source_windows": windows, "sources_sha256": {name: digest(name) for name in (
        "source/Picks.csv", "source/Choices.json", "support/Choices.csv", "lookup/Catalog.json",
        "source/Plan.md", "support/Plan.md", "mix/Plan.md", "affordable/Plan.md",
        "feasible/Plan.md", "continuation/Plan.md", "timing/Plan.md", "transfer/Plan.md",
        "../teams/low_turnover/Protocol.md", "ideas/round25/Plan.md"
    )}
}
payload = json.dumps(evidence, indent=2, sort_keys=True) + "\n"
output = here / "Check.json"
if sys.argv[1:] == ["save"]:
    with output.open("x", encoding="utf-8", newline="\n") as f:
        f.write(payload)
else:
    assert not sys.argv[1:]
assert output.read_bytes() == payload.encode("utf-8")
print(reports, windows)
