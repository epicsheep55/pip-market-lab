"""PIP-209 frozen scoring. No requests, refreshes or simulated wallet interfaces."""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from record import (LAB, SYMS, TEAM, files, instant, read, record, require,
                    validate_runtime, verify_seal)
from data import H, WINDOWS, bounds, load
from study import CASES, RULES, account, compare


def validate_legacy(books):
    doc = read(LAB / "run01/arm-11.json")
    require(doc["arm"] == 11 and doc["books"]["majors"]["label"] == "Adaptive mix", "arm")
    checks = []
    for ref in doc["books"]["majors"]["outcomes"]:
        key = ref["phase"] + "/" + ref["scenario"] + "/baseline"
        new = books[key]
        rows = [x[:6] + [round(x[6], 12)] + x[7:] for x in new["trades"]]
        require(ref["trades"] == rows, "legacy sale " + key)
        require(new["sol"] == ref["hold_sol"] and ref["unresolved"] is None, "legacy hold")
        for name in ("n", "wins", "net", "draw", "closed_net"):
            require(new[name] == ref[name], name + " " + key)
        for name in ("reviews", "signals", "overlap", "too_small"):
            require(new[name] == ref["audit"].get(name, 0), name + " " + key)
        require(new["late"] == ref["audit"].get("window_end", 0), "window")
        checks.append(dict(key=key, sales=len(rows), method="original ledger, ratio to 12 decimals",
                           net=new["net"], draw=new["draw"], sol=new["sol"]))
    require(len(checks) == 9, "Round 1 coverage")
    return checks


def validate_extension(books, signals, tape):
    prior = LAB / "teams/later_prices"
    ref = read(prior / "Results.json")
    calendar = read(prior / "Calendar.json")
    checks = []
    a, b = bounds("extension")
    ratio = tape.bar("SOLUSDT", b - 1)[0] / tape.bar("SOLUSDT", a + 1)[0]
    require(calendar["sol_ratio"] == ratio.hex(), "SOL ratio")
    for case in CASES:
        key = "extension/" + case + "/baseline"
        obj = books[key]
        result = ref["small|" + ("higher" if case == "stress" else case)]
        require(not obj["smaller"] and not obj["too_small"], "extension original ticket")
        for k in ("n", "wins", "net", "draw", "sol", "debits", "credits", "gross"):
            require(obj[k] == result["account"][k], "extension " + k)
        require(result["changes"] == [r[7] for r in obj["trades"]], "extension nets")
        require(calendar["events"] == [r[:5] + [r[6].hex()] for r in obj["trades"]],
                "extension chronology")
        reviews = []
        for d, status in zip(range(a, b, 6), obj["statuses"], strict=True):
            v = signals[d]
            reviews.append([d * H, v.eligible, v.rising, v.winner,
                            "busy" if status == "overlap" else status])
        require(reviews == calendar["reviews"], "extension review")
        checks.append(dict(key=key, sales=obj["n"], method="extension exact binary64",
                           reviews=len(reviews), net=obj["net"], draw=obj["draw"], sol=obj["sol"]))
    return checks


def source_summary(proof, signals):
    proof["distinct_reviews"] = len(signals)
    proof["distinct_nominations"] = sum(v.winner is not None for v in signals.values())
    proof["windows"] = {}
    for window in WINDOWS:
        a, b = bounds(window)
        dates = list(range(a, b, 6))
        eligible = sum(d + 25 < b for d in dates)
        # Each normal position blocks the next four six-hour reviews after D.
        proof["windows"][window] = dict(
            first=a * H, end_exclusive=b * H, reviews=len(dates),
            nominations=sum(signals[d].winner is not None for d in dates),
            regime_counts=dict(Counter(signals[d].regime for d in dates)),
            admissible_reviews=eligible, max_sales_no_stops=(eligible + 4) // 5,
            slots_needed_for_hundred=max(0, 5 * 99 + 1 - eligible))
    return proof


def summarize_coverage(proof, books):
    proof["main_accounts"] = len(books)
    proof["sales_rows"] = sum(v["n"] for v in books.values())
    proof["distinct_entries"] = len({(r[1], r[2]) for v in books.values() for r in v["trades"]})
    proof["distinct_sales"] = len({(r[1], r[2], r[3]) for v in books.values() for r in v["trades"]})
    proof["no_entry"] = sum(v["reasons"].get("no_entry", 0) for v in books.values())
    proof["unresolved"] = sum(v["unresolved"] is not None for v in books.values())
    proof["by_rule"] = {}
    for rule in RULES:
        selected = [v for k, v in books.items() if k.endswith("/" + rule)]
        proof["by_rule"][rule] = dict(
            rows=sum(v["n"] for v in selected),
            distinct_entries=len({(r[1], r[2]) for v in selected for r in v["trades"]}),
            distinct_sales=len({(r[1], r[2], r[3]) for v in selected for r in v["trades"]}))
    return proof


def score():
    tape, proof = load()
    left, right = bounds("explore")[0], bounds("extension")[1]
    signals = tape.series(left, right, SYMS)
    source_summary(proof, signals)
    books = {}
    for w in WINDOWS:
        a, b = bounds(w)
        for case in CASES:
            books[f"{w}/{case}/baseline"] = account(tape, signals, a, b, case, "baseline")
    checks = validate_legacy(books) + validate_extension(books, signals, tape)
    comparisons = {}
    for w in WINDOWS:
        a, b = bounds(w)
        for case in CASES:
            key = f"{w}/{case}"
            obj = account(tape, signals, a, b, case, "persist")
            books[key + "/persist"] = obj
            comparisons[key] = compare(books[key + "/baseline"], obj)
    require(len(books) == 30 and len(comparisons) == 15, "scenario count")
    summarize_coverage(proof, books)
    reranked = {}
    for asset in SYMS:
        selected = [k for k, v in books.items() if v["best_asset"] == asset]
        if not selected:
            continue
        subset = tuple(s for s in SYMS if s != asset)
        available = tape.series(left, right, subset)
        for key in selected:
            window, case, rule = key.split("/")
            a, b = bounds(window)
            diag = account(tape, available, a, b, case, rule)
            require(all(r[1] != asset for r in diag["trades"]), "excluded asset reappears")
            reranked[key] = dict(excluded=asset, account=diag)
    for key in books.keys() - reranked.keys():
        require(books[key]["best_asset"] is None, "unreported best asset")
        reranked[key] = dict(excluded=None, account=None)
    proof["reranked"] = sum(v["excluded"] is not None for v in reranked.values())
    proof["required"] = {k: v["pass_all"] for k, v in comparisons.items()
                         if not k.startswith("explore/") and not k.endswith("/lower")}
    require(len(proof["required"]) == 8, "required test count")
    proof["passes"] = all(proof["required"].values())
    review_rows = [[d * H, v.winner, v.regime, v.eligible, v.rising] for d, v in signals.items()]
    return {"Controls.json": checks, "Signals.json": review_rows, "Accounts.json": books,
            "Comparisons.json": comparisons, "Coverage.json": proof, "Exclusions.json": reranked}


def main():
    validate_runtime()
    require(len(sys.argv) == 3 and sys.argv[1] in ("make", "repeat"), "mode")
    create = sys.argv[1] == "make"
    pin = verify_seal(sys.argv[2])
    if create:
        require(not (TEAM / "Receipt.json").exists(), "already scored")
    start = instant()
    output = score()
    hashes = {k: record(k, v, create) for k, v in output.items()}
    verify_seal(pin)
    if create:
        receipt = dict(start=start, finished=instant(), method=pin, inputs=read(TEAM / "Seal.json")["method"]["freeze"],
                       hashes=hashes)
    else:
        receipt = read(TEAM / "Receipt.json")
        require(receipt["method"] == pin and receipt["hashes"] == hashes, "result receipt")
    print("receipt", record("Receipt.json", receipt, create))
    print("coverage", output["Coverage.json"])
    for k, v in output["Comparisons.json"].items():
        new = output["Accounts.json"][k + "/persist"]
        print(k, "net", new["net"], "sales", new["n"], "change", v["delta"],
              "failed", [n for n, ok in v["checks"].items() if not ok])


if __name__ == "__main__":
    main()
