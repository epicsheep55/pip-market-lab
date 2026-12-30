"""Verify locked searches and original gaps offline with Python 3.12."""
import csv
import hashlib
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path


HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "published_leaders"
RECEIPT = "f27d8a729873ce164337f6a520b5baa25c12f7e02a3b5ffa3c2e70b19161972c"
SELECT = "signal_year rank ticker issuer published as_of basis search_pass url note".split()
VALUE = "signal_year rank ticker method start end percent precision source note".split()


def check(test, label):
    if not test:
        raise ValueError(label)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def read_rows(path, headers=None):
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    check(rows and all(None not in r and None not in r.values() for r in rows), path)
    if headers:
        check(list(rows[0]) == headers, path)
    return rows


def time_utc(stamp):
    dt = datetime.fromisoformat(stamp)
    check(dt.utcoffset() == timedelta(0), stamp)
    return dt


def verify_earlier():
    lock = read_json(HERE / "Freeze.json")
    for key, path in (("sha256", HERE / "Plan.md"), ("prior_plan", PRIOR / "Plan.md"),
                      ("hurdle_plan", HERE / "../../leader_hurdle/Plan.md")):
        check(digest(path) == lock[key], path)
    receipt = PRIOR / "Receipt.json"
    check(digest(receipt) == RECEIPT, "Source receipt changed")
    inputs = read_json(receipt)
    for field in ("input_sha256", "output_sha256"):
        for name, expected in inputs[field].items():
            check(digest(PRIOR / name) == expected, name)
    for name in ("Fresh.csv", "Carry.csv"):
        rows = read_rows(PRIOR / name)
        gaps = [(r["year"], r["cost"]) for r in rows if r["basket"] == ""]
        check(gaps == [(y, cost) for cost in ("standard", "higher") for y in ("2016", "2023")],
              "Unexpected gap in " + name)
    return time_utc(lock["utc"])


def verify_block(year, start):
    folder = HERE / f"dec{year % 100:02d}"
    lock = read_json(folder / "SelectionLock.json")
    check(time_utc(lock["utc"]) >= start, "Selection before plan")
    check(lock["sha256"].lower() == digest(folder / "Selections.csv"), "Selections changed")
    selected = read_rows(folder / "Selections.csv", SELECT)
    outcomes = read_rows(folder / "Outcomes.csv", VALUE)
    for rows in (selected, outcomes):
        check([(r["signal_year"], r["rank"]) for r in rows] == [(str(year), str(i)) for i in range(1, 6)],
              "Missing or duplicated ranks")
    tickers = [s["ticker"] for s in selected if s["ticker"]]
    check(len(tickers) in (0, 5) and len(set(tickers)) == len(tickers), "Partial list or duplicate")
    check(len({(s["url"], s["published"], s["as_of"], s["search_pass"]) for s in selected}) == 1,
          "Mixed sources")
    for s, v in zip(selected, outcomes, strict=True):
        check(s["ticker"] == v["ticker"], "Ticker mismatch")
        if not s["ticker"]:
            check(not any(s[k] for k in SELECT[3:-1]) and s["note"], "Spurious selection evidence")
            check(v["method"] == "missing", "Value assigned without a selection")
        else:
            check(s["search_pass"] in list("12345") and s["issuer"] and s["basis"], "Missing list evidence")
        if v["method"] == "missing":
            check(not any(v[k] for k in VALUE[4:8]), "Missing position assigned a value")
    return dict(holding_year=year + 1, listed=len(tickers), valued=sum(v["method"] != "missing" for v in outcomes))


def verify_search():
    first = read_json(HERE / "dec15/Search.json")
    second = read_rows(HERE / "dec22/Results.csv")
    details = []
    for year, order in ((2015, [1, 2, 3, 4, 5]), (2022, [2, 3, 5])):
        notes = (HERE / f"dec{year % 100}/README.md").read_text(encoding="utf-8-sig")
        check(notes.count(f"after:{year}-11-30 before:{year}-12-30") == len(order), "Query dates")
        if year == 2015:
            check([p["pass"] for p in first] == order, "2015 pass order")
            check(all(p["query"] in notes for p in first), "Queries disagree")
            entries = [(p["pass"], r["position"], r["url"], r.get("check", "").split(" · ")[0])
                       for p in first for r in p["ordered_results"]]
        else:
            entries = [(int(r["pass"]), int(r["result_position"]), r["url"], r["candidate_open"])
                       for r in second]
        check(list(dict.fromkeys(row[0] for row in entries)) == order, "Wrong pass order")
        for q in order:
            positions = [r[1] for r in entries if r[0] == q]
            check(positions == list(range(1, len(positions) + 1)) and len(positions) <= 15, "Result order")
        attempts = [int(r[3]) for r in entries if r[3].isdigit()]
        check(attempts == list(range(1, 9)) and entries[-1][3] == "8", "Candidate budget")
        details.append(dict(signal_year=year, passes=order, positions=len(entries),
                            candidate_attempts=len(attempts), distinct_literal_urls=len({r[2] for r in entries})))
    return details


def run():
    check(sys.version_info[:2] == (3, 12), "Use Python 3.12")
    started = verify_earlier()
    blocks = [verify_block(y, started) for y in (2015, 2022)]
    check(all(r["listed"] == r["valued"] == 0 for r in blocks), "Withhold an unexpected result")
    files = ["Plan.md", "Freeze.json", "verify.py", "README.md", "dec15/Search.json", "dec22/Results.csv",
             "independent/check.py", "independent/check_suffix_attempt.py", "independent/Review.md"]
    files.extend(folder + "/" + f for folder in ("dec15", "dec22")
                 for f in ("Selections.csv", "SelectionLock.json", "Outcomes.csv", "README.md"))
    result = dict(plan_utc=started.isoformat(), years=blocks, searches=verify_search(), original_receipt_sha256=RECEIPT,
                  input_sha256={name: digest(HERE / name) for name in files})
    path = HERE / "Receipt.json"
    if sys.argv[1:] == ["--seal"]:
        with path.open("x", encoding="utf-8", newline="\n") as f:
            json.dump(result, f, indent=2)
            f.write("\n")
    elif sys.argv[1:]:
        raise SystemExit("Run without arguments to verify the sealed record")
    check(result == read_json(path), "Unexpected change to press search")
    print(json.dumps(blocks), "Earlier evidence unchanged.")


if __name__ == "__main__":
    run()
