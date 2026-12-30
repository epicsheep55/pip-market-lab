"""PIP-409. Recover maximum counts and nomination transitions from frozen rank cells."""
import argparse
import csv
import hashlib
import runpy
from collections import Counter
from datetime import timedelta
from pathlib import Path


OUT = Path(__file__).resolve().parent
ROOT = OUT.parent
PRIOR = OUT.parents[1] / "round49/expansion/logic.py"
PLAN = "9c33f3bc9fef619382e87f357d2680b1bb15c9903b21d95e933fe5a1fd14ab52"
if hashlib.sha256(PRIOR.read_bytes()).hexdigest() != "f581106ed35205dbc6b384d1ad510f1f27bdfbfa6c661083284dd7de0804f3b2":
    raise ValueError("prior schema helper changed")
lib = runpy.run_path(str(PRIOR))
COINS, RAW = lib["COINS"], lib["RAW"]
read, require, select = lib["read"], lib["require"], lib["select"]
TYPES = ("both_blank", "retained", "switch", "added", "dropped")


def assess(row, binary):
    daily = int(row["rising"])
    require(0 <= daily <= 7, "invalid breadth")
    if binary:
        require(all(len(row[s]) == 6 and set(row[s]) <= {"0", "1"} for s in COINS), "invalid win bits")
        values = {s: row[s].count("1") for s in COINS}
    else:
        values = {s: int(row[s]) for s in COINS}
        require(all(0 <= n <= int(row["down_hours"]) <= 24 for n in values.values()), "prior count")
    ranked = select(values, daily >= 4)
    require((int(row["maximum"]), int(row["ties"]), row["winner"]) == ranked[:3], "ranking discrepancy")
    return ranked, values


def compare(before, after):
    require(before["rising"] == after["rising"], "daily gate changed")
    old, prior = assess(before, False)
    new, values = assess(after, True)
    a, b = old[2], new[2]
    if a and b:
        change = "retained" if a == b else "switch"
    elif a:
        change = "dropped"
    elif b:
        change = "added"
    else:
        change = "both_blank"
    return dict(raw=a, new=b, daily_pass=int(int(after["rising"]) >= 4),
                raw_max=old[0], maximum=new[0], raw_ties=old[1], ties=new[1],
                raw_state=old[3], new_state=new[3], transition=change,
                old_winner_new_score=values.get(a, ""), new_winner_old_score=prior.get(b, ""),
                **values)


def summarize(tag, rows):
    passed = [r for r in rows if r["daily_pass"]]
    transition = Counter(r["transition"] for r in rows)
    summary = dict(tag, reviews=len(rows), daily_pass=len(passed),
                   raw_picks=sum(bool(r["raw"]) for r in rows),
                   new_picks=sum(bool(r["new"]) for r in rows),
                   zero_max=sum(r["maximum"] == 0 for r in passed),
                   positive_ties=sum(r["maximum"] > 0 and r["ties"] >= 2 for r in passed),
                   all_ties=sum(r["ties"] >= 2 for r in rows),
                   **{t: transition[t] for t in TYPES})
    for n in range(2, 8):
        summary[f"passed_positive_{n}_way_tie"] = sum(r["maximum"] > 0 and r["ties"] == n for r in passed)
    require(summary["zero_max"] + summary["positive_ties"] + summary["new_picks"] == len(passed), "gate")
    require(summary["retained"] + summary["switch"] + summary["added"] == summary["new_picks"], "new")
    require(summary["retained"] + summary["switch"] + summary["dropped"] == summary["raw_picks"], "old")
    require(sum(transition.values()) == len(rows), "changes")
    distribution = []
    for score in range(7):
        subset = [r for r in rows if r["maximum"] == score]
        qualified = [r for r in subset if r["daily_pass"]]
        distribution.append(dict(tag, score=score, all_coin_cells=sum(r[s] == score for r in rows for s in COINS),
                                 passed_coin_cells=sum(r[s] == score for r in passed for s in COINS),
                                 all_maxima=len(subset), all_tied_maxima=sum(r["ties"] > 1 for r in subset),
                                 passed_maxima=len(qualified), passed_tied_maxima=sum(r["ties"] > 1 for r in qualified),
                                 nominations=sum(bool(r["new"]) for r in qualified)))
    for key, expected in (("all_coin_cells", 7 * len(rows)), ("passed_coin_cells", 7 * len(passed)),
                          ("all_maxima", len(rows)), ("passed_maxima", len(passed)),
                          ("nominations", summary["new_picks"])):
        require(sum(r[key] for r in distribution) == expected, key)
    return summary, distribution


def run(choice_hash, rank_hash):
    require(hashlib.sha256((ROOT/"Plan.md").read_bytes()).hexdigest() == PLAN, "plan")
    ranks = [read(book/"breadth/Ranks.csv", pin, ("feed", "decision"))
             for book, pin in ((RAW, lib["PRIOR_RANKS"]), (ROOT, rank_hash))]
    chosen = [read(book/"breadth/Choices.csv", pin, ("decision",))
              for book, pin in ((RAW, lib["PRIOR_CHOICES"]), (ROOT, choice_hash))]
    require(all(len(r)==3896 for r in ranks) and all(len(c)==1948 for c in chosen), "review counts")
    changes, logic, scores = [], [], []
    for feed in lib["FEEDS"]:
        feed_rows = []
        for i in range(1948):
            d = (lib["START"]+timedelta(hours=6*i)).strftime("%Y-%m-%dT%H:%MZ")
            row = compare(*(table[feed,d] for table in ranks))
            require((row["raw"],row["new"]) == tuple(c[d,][feed] for c in chosen), "choice mismatch")
            feed_rows.append(dict(feed=feed, decision=d, **row))
        changes.extend(feed_rows)
        for window, rows in (("full",feed_rows),("restart",feed_rows[-488:])):
            summary, distribution = summarize(dict(window=window, feed=feed), rows)
            logic.append(summary)
            scores.extend(distribution)
    exports = (("Logic.csv", logic), ("Scores.csv", scores), ("Changes.csv", changes))
    require(not any((OUT / name).exists() for name, _ in exports), "keep earlier outputs")
    for name, records in exports:
        with (OUT/name).open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(records[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(records)
        print(name, len(records), hashlib.sha256((OUT/name).read_bytes()).hexdigest())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--choices", required=True)
    cli.add_argument("--ranks", required=True)
    args = cli.parse_args()
    run(args.choices, args.ranks)
