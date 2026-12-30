"""Verify a saved comparison using only the retained ledgers, definitions and assignments."""
import argparse
import calendar
import csv
import hashlib
import json
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D, ROUND_HALF_UP
from itertools import product
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
PIN = "268466369de24407ee2f0c8abd041076c3e50eb21d3a572b43fe075ceab70110"
SAMPLE = "ac8bb453aab6f0d82fb6a6ac28afc6e1fc5ff62986ab2912eef90cf05ea8f71a"
NAMES = {
    "original": "Original", "weekly": "Weekly strength", "impulse": "Six-hour rise",
    "size": "Check size first", "rotate": "Alternate coins", "both": "Size and rotation",
    "confirmed": "Second opinion", "plurality": "Nine methods",
}
ALIASES = {"original":"original", "costs/impulse":"impulse", "robustness/omit_jump":"weekly"}
DATES = {
    "early": ["Earlier", "8 Jul 2024", "24 Jul 2025", 11],
    "later": ["Later", "1 Aug 2025", "27 Dec 2026", 16],
    "recent": ["Restart", "1 Aug 2026", "27 Dec 2026", 4],
}
FEES = ("0", "200", "310", "3100")
START = D("8")


def path(name):
    dest = (ROOT/name).resolve()
    assert dest.is_relative_to(ROOT) and dest.is_file(), name
    return dest


def digest(name):
    return hashlib.sha256(path(name).read_bytes()).hexdigest()


def unique(pairs):
    assert len(dict(pairs)) == len(pairs), "duplicate JSON key"
    return dict(pairs)


def load(name):
    return json.loads(path(name).read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def assignments(facts, sources):
    steps = load("evidence/Steps.json")
    teams = steps["work"]["teams"]
    roster = set()
    for team in teams:
        records = load(f"{team}/Team.json")
        assert len(records) == 10
        for r in records:
            assert team == r["team"] and (team, r["id"]) not in roster
            assert set(steps["work"]["fields"]) <= r.keys()
            roster.add((team, r["id"]))
            note = f"{team}/{r['file']}"
            assert digest(note) == sources[note], note
    metadata = facts["evidence"]
    prior = load("preflight/Verified.json")
    assert metadata["teams"] == len(teams) == 5
    assert metadata["assignments"] == len(roster) == prior["assignments"] == 50
    assert prior["overlap"]["overlap"] == [metadata["overlap"]]
    dispatch = load("evidence/round6/Dispatch.json")
    assert dispatch == facts["queue"] and len(dispatch) == len(teams)
    assert {d["team"] for d in dispatch} == set(teams)
    for record, pre in zip(dispatch, prior["handoff"], strict=True):
        key = record["team"], record["owner"]
        assert key in roster and "/".join(key) == pre["owner"]
        assert digest(record["file"]) == sources[record["file"]]
    sample = metadata["sample"]
    assert sample == load("evidence/round3/Queue.json")[0]
    assert sample["unit"] == "unseen priced round trips" and sample["state"] == "blocked"
    assert sample["done"] == 0 and sample["total"] == steps["sample"]["threshold"] == 100
    assert digest(sample["file"]) == SAMPLE
    assert "weekly rule" in sample["result"] and "No verified execution match" in path(
        sample["file"]).read_text(encoding="utf8")
    if sample["file"] not in sources:
        print("Sample reference pinned separately in this audit", sample["file"])
    counts = load("evidence/round7/Overlap.json")["counts"]
    assert metadata["screen"] == {str(c["filters"]): {
        "ten": c["at_least_ten"], "no_other_selector": c["zero_alternative_matches"]
    } for c in counts}
    # The archived handoff cites the 28-method result. The 30-method statement
    # also needs its two-method extension. Check their saved links and scope.
    mix, extension = load("mix/Result.json"), load("support/Extension.json")
    assert mix["count"] == 28 * len(FEES) and mix["tests"]["200"]["proves_no_positive_average"]
    assert extension["bounds"] == sources["mix/Result.json"]
    assert extension["support"] == sources["support/Agreement.json"]
    assert extension["all_earlier_upper_bounds_apply"] and len(extension["checks"]) == 8
    assert {(r["method"], str(r["micro"])) for r in extension["checks"]} == set(
        product(("confirmed", "plurality"), FEES))
    assert all(t["old_simple_holds"] and t["old_tight_holds"] for t in extension["checks"])
    print("5 teams, 50 assignments, 5 conditional owners, 0/100 unseen weekly records")


def bounds(period):
    _, first, last, n = DATES[period]
    first, last = (datetime.strptime(s, "%d %b %Y").date() for s in (first, last))
    months = set()
    cursor = first
    while cursor <= last:
        if cursor.day == 1 and cursor.replace(day=calendar.monthrange(cursor.year, cursor.month)[1]) <= last:
            months.add(cursor.isoformat()[:7])
        cursor += timedelta(days=1)
    assert len(months) == n
    assert not months.intersection({"2024-07", "2025-07", "2026-12"})
    return first, last, months


def rows(prefix, filename):
    with path(prefix + filename).open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f, strict=True):
            if "rule" in r:
                if r["rule"] not in ALIASES or r.get("period", "early") != "early":
                    continue
                name = ALIASES[r["rule"]]
            else:
                name = "weekly" if r["strategy"] == "usual" else r["strategy"]
            period = r.get("period", r.get("span"))
            yield (name, "later" if period == "all" else period, r["micro"]), r


def compare(key, account, ledger, days, output):
    method, period, fee = key
    first, last, months = days
    assert account["missing"] == account["unresolved"] == "0", key
    assert output["trades"] == int(account["sales"]) == len(ledger), key
    mapping = {"asset":"no_asset", "best":"no_best", "cash":"cash", "draw":"drawdown",
               "fees":"cost", "gross":"gross", "passive":"passive"}
    for field, raw in mapping.items():
        assert D(output[field]) == D(account[raw]), (key, field)
    balance = peak = START
    draw = D(0)
    coins, monthly = Counter(), Counter()
    plot = []
    gains = []
    previous = None
    for row in ledger:
        dt = datetime.fromisoformat(row["exit"])
        assert dt.tzinfo == timezone.utc and first <= dt.date() <= last, key
        assert previous is None or previous < dt, key
        previous = dt
        amount = D(row["net"])
        gains.append(amount)
        balance += amount
        assert balance == D(row.get("settled", row.get("closed"))), key
        peak = max(peak, balance)
        draw = max(draw, peak-balance)
        monthly[row["exit"][:7]] += amount
        coins[row["symbol"]] += amount
        plot.append((int(dt.timestamp()), row["symbol"], amount, balance))
    assert balance == D(output["cash"]) == START + D(output["gross"]) - D(output["fees"]), key
    assert draw == D(output["draw"]), key
    assert output["wins"] == int(account["positive"]) == sum(g > 0 for g in gains), key
    assert balance - max([D(0), *gains]) == D(output["best"]), key
    leader = max([D(0), *coins.values()])
    assert balance - leader == D(output["asset"]) and leader == D(output["contribution"]), key
    if leader:
        assert coins[output["top"]] == leader, key
    else:
        assert output["top"] == "", key
    assert output["months"] == sum(monthly[m] > 0 for m in months), key
    assert output["allMonths"] == len(months), key
    assert ("plot" in output) == (fee == "0"), key
    if "plot" in output:
        actual = [(stamp, coin, D(net), D(cash)) for stamp,coin,net,cash in output["plot"]]
        assert plot == actual, key


def ledgers(methods):
    expected = set(product(NAMES, DATES, FEES))
    periods = {p:bounds(p) for p in DATES}
    seen = Counter()
    for prefix in ("", "transfer/", "affordable/", "support/"):
        ledger = defaultdict(list)
        for key, row in rows(prefix, "Sales.csv"):
            ledger[key].append(row)
        for key, account in rows(prefix, "Accounts.csv"):
            name, period, fee = key
            compare(key, account, ledger.pop(key), periods[period], methods[name][period]["settings"][fee])
            seen[key] += 1
        assert not ledger, prefix
    assert set(seen) == expected and len(seen) == 96
    assert all(n == (3 if k[0] == "weekly" else 1) for k,n in seen.items())
    total = sum(methods[m][p]["settings"][f]["trades"] for m,p,f in expected)
    plotted = sum(len(methods[m][p]["settings"]["0"]["plot"]) for m,p in product(NAMES, DATES))
    print(f"{len(seen)} distinct accounts, {total} sale rows, 24 base charts, {plotted} points in UTC order")
    print("Complete UTC sale months", {p:len(periods[p][2]) for p in DATES})


def margins(methods):
    steps = load("evidence/Steps.json")
    cases = {"original": steps}
    for rule, row in load("evidence/round3/Steps.json")["candidates"].items():
        cases[ALIASES[rule]] = row
    assert set(methods) == set(NAMES)
    zero = capped = 0
    for name, period in product(NAMES, DATES):
        method = methods[name]
        assert set(method) == {*DATES, "label", "how"} and method["label"] == NAMES[name]
        row = method[period]
        assert set(row) == {"covers", "passes", "settings"}
        assert set(row["settings"]) == set(FEES)
        base = row["settings"]["0"]
        cash = D(base["cash"])
        thresholds = [D(row["settings"]["200"]["cash"]), D(base["best"]), D(base["asset"])]
        assert row["passes"] == sum(c > START for c in [cash, *thresholds[:2]])
        expected = []
        for end in thresholds:
            if cash <= START:
                expected.append(D(0))
                zero += 1
            elif end >= START:
                expected.append(D(100))
                capped += 1
            else:
                ratio = 100 * (cash-START) / (cash-end)
                expected.append(ratio.quantize(D(".1"), rounding=ROUND_HALF_UP))
        assert list(map(D, row["covers"])) == expected, (name, period, expected, row["covers"])
        if name in cases and period == "later":
            source = cases[name]
            assert expected[:2] == [D(str(b["fill_percent"])) for b in source["bars"]]
            assert row["passes"] == source["goals"]["passed"]
            assert source["goals"]["total"] == 4 and source["goals"]["checks"][3]["state"] == "unknown"
            assert source["sample"]["sales"] == base["trades"]
    print(f"24 historical pass counts, 72 coverage values, {zero} zero on loss, {capped} capped")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sha256", default=PIN)
    pin = parser.parse_args().sha256
    manifest = load("current/Inputs.json")
    assert digest("current/Evidence.json") == manifest["output"] == pin
    assert digest("current/facts.py") == manifest["code"]
    for file, signature in manifest["sources"].items():
        assert digest(file) == signature, file
    data = load("current/Evidence.json")
    assert set(data) == {"dates", "evidence", "queue", "methods"} and data["dates"] == DATES
    assignments(data, manifest["sources"])
    ledgers(data["methods"])
    margins(data["methods"])
    print("Verified comparison", pin)
