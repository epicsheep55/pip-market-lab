"""Read-only review of the progress display. No browser, script execution or replay."""
import csv
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import datetime
from decimal import Decimal as D
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

if not __debug__ or not sys.dont_write_bytecode or sys.version_info[:2] != (3, 12):
    raise SystemExit("Use Python 3.12 -B with assertions enabled")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TEAMS = ("costs", "robustness", "ideas", "execution", "evidence")
LABELED = ("original", "robustness/omit_jump", "costs/impulse")
DRAFTS = {
    "6b61bb3b6363243907d657731b906d94271fbf0edb1240f04baaf416b1a39419":
        "2664f1186b9873a1470bed7d15f89c5357aeec33c2fe8177cc262cea0ddeaa20",
    "9749ba66743239c17d1f4f88465926e54d12294e15e487340c5ae3cd8362713c":
        "aa3470ced091059b86e1fb6e3b2b4911a1dbae973a707b18d84b583c9398c6ea",
}


def no_duplicates(pairs):
    result = {}
    for k, v in pairs:
        assert k not in result, f"Duplicate JSON key {k}"
        result[k] = v
    return result


def invalid(value):
    raise ValueError("Non-finite JSON number " + value)


def decode(raw):
    return json.loads(raw, parse_float=D, object_pairs_hook=no_duplicates, parse_constant=invalid)


def load(name):
    return decode((ROOT / name).read_text(encoding="utf-8-sig"))


def fingerprint(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def references():
    rows = [r for team in TEAMS for r in load(team + "/Team.json")]
    team_ids = {(r["team"], r["id"]): r for r in rows}
    assert len(team_ids) == len(rows) == 50 and all(r["done"] == r["total"] for r in rows)
    assert Counter(r["team"] for r in rows) == {team: 10 for team in TEAMS}
    for r in rows:
        assert (ROOT / r["team"] / r["file"]).is_file()
    queue = load("evidence/round3/Queue.json")
    assert len(queue) == 5 and {r["team"] for r in queue} == set(TEAMS)
    assert all((r["team"], r["id"]) in team_ids and (ROOT / r["file"]).is_file() for r in queue)
    assert [(r["done"], r["total"]) for r in queue] == [(0, 100), (6, 7), (1, 2), (3, 4), (2, 2)]
    definitions = {"original": load("evidence/Steps.json"),
                   **load("evidence/round3/Steps.json")["candidates"]}
    assert set(definitions) == set(LABELED)
    with (ROOT / "Accounts.csv").open(encoding="utf-8-sig", newline="") as src:
        records = list(csv.DictReader(src))
    accounts = {(r["rule"], r["span"], int(r["micro"])): r for r in records}
    assert len(records) == len(accounts) == 200
    assert len({r["rule"] for r in records}) == 25
    for name, item in definitions.items():
        base = accounts[name, "all", 0]
        extra = accounts[name, "all", 200]
        assert item["sample"]["sales"] == int(base["sales"])
        expected = [base["cash"], extra["cash"], base["no_best"], None]
        observed = [r["end_usd"] for r in item["goals"]["checks"]]
        assert observed[-1] is expected[-1] is None
        assert [D(v) for v in expected[:-1]] == [D(v) for v in observed[:-1]]
        assert item["goals"]["checks"][-1]["state"] == "unknown"
        assert item["goals"]["total"] == 4 and item["goals"]["passed"] == (1 if name == "original" else 3)
        assert [(b["id"], D(b["end_usd"])) for b in item["bars"]] == [
            ("extra", D(extra["cash"])), ("winner", D(base["no_best"]))]
    assert [b["gap_cents"] for b in definitions["original"]["bars"]] == ["3.66", "28.63"]
    assert [b["percent"] for b in definitions["original"]["bars"]] == [D("65.5"), D("19.5")]
    for name, labels in zip(LABELED[1:], [["77.54", "47.29"], ["71.11", "42.11"]], strict=True):
        bars = definitions[name]["bars"]
        assert [b["surplus_cents"] for b in bars] == labels
        assert all(b["fill_percent"] == 100 < b["percent"] and b["state"] == "pass" for b in bars)
    return team_ids, queue, definitions, accounts


class Document(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.scripts = []
        self.current = None
        self.tags = []
        self.labels = []

    def handle_starttag(self, tag, attrs):
        d = no_duplicates(attrs)
        self.tags.append((tag, d))
        if tag == "script":
            assert self.current is None
            self.current = (d, [])

    def handle_data(self, data):
        if self.current is None:
            self.labels.append(data)
        else:
            self.current[1].append(data)

    def handle_endtag(self, tag):
        if tag == "script":
            assert self.current is not None
            attrs, parts = self.current
            self.scripts.append((attrs, "".join(parts)))
            self.current = None


def document(path):
    parser = Document()
    parser.feed(path.read_text(encoding="utf-8-sig"))
    parser.close()
    assert parser.current is None
    raw, = [script for attrs, script in parser.scripts if attrs.get("id") == "facts"]
    facts = decode(raw)
    return parser, facts


def table(name):
    with (ROOT / name).open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def review(path, digest, refs):
    assert fingerprint(path) == digest
    doc, facts = document(path)
    owners, queue, definitions, accounts = refs
    targets = []

    def local(url):
        parts = urlsplit(url)
        assert not (parts.netloc or parts.scheme or parts.query)
        dest = (path.parent / unquote(parts.path)).resolve()
        assert dest.is_relative_to(ROOT) and dest.is_file(), url
        targets.append(dest)
        return dest

    assert facts["review"] == "2026-12-29"
    assert facts["start"] == datetime.fromisoformat("2025-08-01T00:00Z").timestamp()
    assert facts["end"] == datetime.fromisoformat("2026-12-28T00:00Z").timestamp()
    assert [m["rule"] for m in facts["methods"]] == list(LABELED)
    points = {r: [] for r in LABELED}
    for row in table("Sales.csv"):
        if row["span"] == "all" and row["micro"] == "0" and row["rule"] in LABELED:
            points[row["rule"]].append([int(datetime.fromisoformat(row["exit"]).timestamp()), row["settled"]])
    months = {r["rule"]: r for r in table("evidence/round2/Monthly.csv")
              if r["span"] == "all" and r["micro"] == "0"}
    earlier = {r["rule"]: r["cash"] for r in table("transfer/Accounts.csv")
               if r["period"] == "early" and r["micro"] == "0"}
    omitted = {(r["rule"], r["omitted"]): r["cash"] for r in table("leaveout/Accounts.csv")
               if r["period"] == "full" and r["micro"] == "0"}
    independent = {(r["rule"], r["micro"]): r for r in table("evidence/calculator/Accounts.csv")
                   if r["span"] == "all" and r["rule"] in LABELED}
    cost_bound = {r["rule"]: r for r in table("costs/round3/Bounds.csv") if r["period"] == "all"}
    for idx, m in enumerate(facts["methods"]):
        name = m["rule"]
        for key in ("goals", "bars", "sample"):
            assert m[key] == definitions[name][key], (name, key)
        assert m["plot"] == points[name] and len(points[name]) == m["sample"]["sales"]
        assert int(months[name]["full_months"]) == 16 and m["months"] == int(months[name]["gained"])
        assert D(m["early"]) == D(earlier[name]) < 8
        assert D(m["recent"]) == D(accounts[name, "recent", 0]["cash"])
        assert D(m["gain"]) == D(accounts[name, "all", 0]["total_net"]) > 0
        assert m["biggestCoin"] == "ZEC" == cost_bound[name]["leader"]
        assert D(cost_bound[name]["gross_usd"]) < 0
        assert D(m["lostCoin"]) == D(accounts[name, "all", 0]["asset_gain"])
        assert round(float(m["gain"]) * 100 / float(m["lostCoin"]), 1) == (10.2, 77.5, 74.0)[idx]
        assert f"{(8-float(m['prices']['0']['no_asset']))*100:.2f}" == ("61.02", "24.03", "27.36")[idx]
        for bar in m["bars"]:
            label = "surplus_cents" if D(bar["end_usd"]) > 8 else "gap_cents"
            assert f"{abs(float(bar['end_usd'])-8)*100:.2f}" == bar[label]
        assert m["reranked"] == {s: v for (n, s), v in omitted.items() if n == name}
        assert len(m["reranked"]) == 7 and set(m["prices"]) == {"0", "200", "310", "3100"}
        for fee, row in m["prices"].items():
            assert set(row) == set("sales cash no_best no_asset drawdown passive positive".split())
            assert independent[name, fee]["best_asset"] == "ZEC"
            for key, amount in row.items():
                assert D(amount) == D(accounts[name, "all", int(fee)][key]) == D(independent[name, fee][key])
    assert len(facts["results"]) == 25
    assert {r["rule"] for r in facts["results"]} == {k[0] for k in accounts}
    assert Counter(r["team"] for r in facts["results"]) == {"costs": 8, "ideas": 8, "robustness": 8, "original": 1}
    for r in facts["results"]:
        name = r["rule"]
        assert name.split("/")[0] == r["team"]
        for key in ("sales", "cash", "no_best", "no_asset"):
            assert D(r[key]) == D(accounts[name, "all", 0][key])
        assert D(r["extra"]) == D(accounts[name, "all", 200]["cash"])
        assert D(r["recent"]) == D(accounts[name, "recent", 0]["cash"])
    screen = load("Screen.json")
    assert screen["distinct"] == 25 and not screen["passed"]
    assert fingerprint(ROOT / "Accounts.csv") == screen["accounts"]
    assert fingerprint(ROOT / "Sales.csv") == screen["trades"]
    pair, = (r for r in table("Pairs.csv") if {r["a"], r["b"]} == {"costs/range_room", "original"})
    assert pair["same_nonempty"] == "1144" and pair["union"] == "1155"
    seen = []
    assert set(facts["teams"]) == set(TEAMS)
    for team, info in facts["teams"].items():
        assert len(info["people"]) == 10
        assert info["task"] == definitions["original"]["work"]["teams"][team]
        for person in info["people"]:
            key = (team, person["id"])
            seen.append(key)
            ref = owners[key]
            assert local(person["file"]) == ROOT / team / ref["file"]
            assert {**person, "file": ref["file"]} == ref
        for _, link in info["links"]:
            local(link)
    assert len(seen) == len(set(seen)) == 50 and set(seen) == set(owners)
    for entry, original in zip(facts["queue"], queue, strict=True):
        assert local(entry["file"]) == ROOT / original["file"]
        assert all(entry[k] == value for k, value in original.items() if k != "file")
        if entry.get("followup"):
            local(entry["followup"])
    for _, link in facts["sources"]:
        local(link)
    for attr, order in (("data-pick", ["1", "2", "0"]), ("data-fee", ["0", "200", "310", "3100"])):
        assert [a[attr] for tag, a in doc.tags if tag == "button" and attr in a] == order
        assert [a[attr] for _, a in doc.tags if attr in a and a["aria-pressed"] == "true"] == [order[0]]
    controls, = (script.strip() for attrs, script in doc.scripts if attrs.get("id") != "facts")
    script_hash = hashlib.sha256(controls.encode()).hexdigest()
    if digest in DRAFTS:
        assert script_hash == DRAFTS[digest]
    else:
        assert controls == (path.parent / "interact.js").read_text(encoding="utf-8-sig").strip()
    assert all(tag not in {"form", "object", "iframe", "embed"} and "src" not in a for tag, a in doc.tags)
    policy, = (a["content"] for tag, a in doc.tags if tag == "meta" and
               a.get("http-equiv", "").lower() == "content-security-policy")
    assert all(s in policy for s in ("default-src 'none'", "connect-src 'none'", "form-action 'none'"))
    assert not re.search(r"fetch\s*\(|XMLHttpRequest|WebSocket|sendBeacon|window\.open\(", controls)
    for _, a in doc.tags:
        if "href" in a:
            local(a["href"])
    labels = " ".join(doc.labels)
    assert all(t in labels for t in ("Simulation only", "Keep off", "0 of 24", "50 first assignments",
                                      "24 alternatives and the original", "This page cannot connect a wallet"))
    assert all(t in controls for t in ("b.fill_percent", "m.goals.passed", "a.sales", "m.goals.checks",
                                       "m.reranked.ZEC", "m.prices['0']", "unknown:'Unproven'"))
    if digest != next(iter(DRAFTS)):
        assert all(t in labels for t in ("Winning full months", "Worst closed-sale drop", "stops at 100%",
                                          "recent restart", "historical assignments"))
        assert all(t in controls for t in ("Extra $0.0002 per side", "Without ZEC trades",
                                            "No verified new sample for this rule", "Exclude ZEC from the start"))
    return dict(draft=path.name, sha256=digest, script_sha256=script_hash,
                methods=len(points), chart_points=sum(len(v) for v in points.values()),
                price_rows=len(independent), comparison_rows=len(facts["results"]), checklists=3,
                bars=6, reranked_balances=len(omitted), team_rows=len(seen),
                queue_rows=len(queue), links=len(targets), distinct_targets=len(set(targets)))


if __name__ == "__main__":
    refs = references()
    if len(sys.argv) == 1:
        drafts = [(ROOT / "panel" / f"Draft-{h[:12]}.html", h) for h in DRAFTS]
        assert document(drafts[0][0])[1] == document(drafts[1][0])[1]
        print(json.dumps([review(p, h, refs) for p, h in drafts], indent=2))
    else:
        name, digest = sys.argv[1:]
        path = (ROOT / "panel" / name).resolve()
        assert path.parent == (ROOT / "panel").resolve() and path.suffix == ".html"
        print(json.dumps(review(path, digest, refs), indent=2))
