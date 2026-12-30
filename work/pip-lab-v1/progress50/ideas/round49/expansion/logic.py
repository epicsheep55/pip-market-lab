"""PIP-395 nomination audit. No sell records, account data, or price inputs."""
import argparse
import csv
import hashlib
from collections import Counter
from datetime import datetime, timedelta, timezone
from fractions import Fraction as F
from pathlib import Path


OUT = Path(__file__).resolve().parent
ROOT = OUT.parent
RAW = OUT.parents[1] / "round47"
PLAN = "68289a073abb1065217747c723ab54a8500fc94c6bea2ccb46e45f31c2918e64"
PRIOR_RANKS = "4a0fc7a83252a6465d63b45d6e79cbfe911d28c5d20cdd2d043b45857f0c8355"
PRIOR_CHOICES = "a6f95f569a17602519bd9ffe4b01dce407a70d57da38c93bf716b7fa827691e7"
COINS = "BNB BTC ETH SOL TAO XRP ZEC".split()
FEEDS = ("kucoin", "binance")
START = datetime(2025, 8, 1, tzinfo=timezone.utc)
MODES = ("both_blank", "retained", "added_from_tie", "switch", "dropped_excluded",
         "dropped_nonpositive", "dropped_tie")


def require(test, message):
    if not test:
        raise ValueError(message)


def read(path, pin, fields):
    with path.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == pin, path.name)
    result = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for r in csv.DictReader(stream):
            key = tuple(r[f] for f in fields)
            require(key not in result, "duplicate schedule key")
            result[key] = r
    return result


def select(scores, daily):
    if not scores:
        return None, 0, "", "excluded" if daily else "breadth"
    best = max(scores.values())
    leaders = [s for s in scores if scores[s] == best]
    state = ("breadth" if not daily else "nonpositive" if best <= 0 else
             "tie" if len(leaders) > 1 else "named")
    return best, len(leaders), leaders[0] if state == "named" else "", state


def classification(old, new, raw, scores):
    before, after = old[2], new[2]
    if before and after:
        if before == after:
            return "retained", ""
        require(raw[before] > raw[after], "previous winner was not unique")
        reason = ("excluded" if before not in scores else "nonpositive" if scores[before] <= 0
                  else "lower_positive")
        return "switch", reason
    if before:
        return "dropped_" + new[3], ""
    if after:
        require(old[3] == "tie", "a positive advantage needs a prior positive raw count")
        return "added_from_tie", "former_leader" if raw[after] == old[0] else "below_leaders"
    return "both_blank", ""


def compare(raw_row, revised):
    daily = int(raw_row["rising"]) >= 4
    require(0 <= int(raw_row["rising"]) <= 7 and raw_row["rising"] == revised["rising"], "daily gate")
    old_down = int(raw_row["down_hours"])
    require(0 <= old_down <= 24, "broad decline count")
    raw, scores, widths = {}, {}, {}
    for symbol in COINS:
        w, a, b = map(int, revised[symbol].split("/"))
        require(0 <= a <= w <= old_down and 0 <= b <= 24 - w, "group sizes")
        # On a rise the candidate cannot be one of the decliners. Removing it
        # leaves exactly the same count of other decliners in that hour.
        require(int(raw_row[symbol]) == a, "raw rise count changed")
        raw[symbol] = a
        widths[symbol] = w
        if 0 < w < 24:
            scores[symbol] = F(a, w) - F(b, 24 - w)
    old, new = select(raw, daily), select(scores, daily)
    require((int(raw_row["maximum"]), int(raw_row["ties"]), raw_row["winner"]) == old[:3], "raw ranks")
    highest = f"{new[0].numerator}/{new[0].denominator}" if scores else ""
    require((revised["maximum"], int(revised["ties"]), revised["winner"]) ==
            (highest, new[1], new[2]), "revised ranks")
    transition, why = classification(old, new, raw, scores)
    return dict(raw=old[2], new=new[2], daily=int(daily), raw_state=old[3], new_state=new[3],
                transition=transition, reason=why, raw_max=old[0], new_max=highest,
                raw_top_ties=old[1], new_top_ties=new[1], w0=sum(w == 0 for w in widths.values()),
                w24=sum(w == 24 for w in widths.values()), equal_a=7,
                narrower=sum(w < old_down for w in widths.values()),
                raw_winner_counts=revised[old[2]] if old[2] else "",
                new_winner_counts=revised[new[2]] if new[2] else "",
                raw_winner_score=str(scores[old[2]]) if old[2] in scores else "",
                new_winner_raw_count=raw.get(new[2], ""))


def summarize(feed, window, rows):
    passed = [r for r in rows if r["daily"]]
    counts = Counter(r["transition"] for r in rows)
    states = Counter(r["new_state"] for r in passed)
    switches = Counter(r["reason"] for r in rows if r["transition"] == "switch")
    old_n = sum(bool(r["raw"]) for r in rows)
    new_n = sum(bool(r["new"]) for r in rows)
    require(sum(counts[k] for k in MODES) == len(rows), "transition partition")
    require(new_n == counts["retained"] + counts["switch"] + counts["added_from_tie"], "new count")
    require(old_n == counts["retained"] + counts["switch"] + sum(counts[k] for k in MODES[4:]), "old count")
    return dict(feed=feed, window=window, decisions=len(rows), daily_pass=len(passed),
                raw_picks=old_n, new_picks=new_n, all_raw_a_equal=sum(r["equal_a"] for r in rows),
                narrower_cells=sum(r["narrower"] for r in rows),
                all_w0_cells=sum(r["w0"] for r in rows), all_w24_cells=sum(r["w24"] for r in rows),
                passed_w0_cells=sum(r["w0"] for r in passed), passed_w24_cells=sum(r["w24"] for r in passed),
                no_eligible=states["excluded"], nonpositive=states["nonpositive"], positive_ties=states["tie"],
                **{k: counts[k] for k in MODES}, switch_excluded=switches["excluded"],
                switch_nonpositive=switches["nonpositive"], switch_lower_positive=switches["lower_positive"],
                added_from_below=sum(r["reason"] == "below_leaders" for r in rows))


def run(ranks_hash, choices_hash):
    require(hashlib.sha256((ROOT / "Plan.md").read_bytes()).hexdigest() == PLAN, "plan")
    ranks = [read(folder / "breadth/Ranks.csv", pin, ("feed", "decision"))
             for folder, pin in ((RAW, PRIOR_RANKS), (ROOT, ranks_hash))]
    choices = [read(folder / "breadth/Choices.csv", pin, ("decision",))
               for folder, pin in ((RAW, PRIOR_CHOICES), (ROOT, choices_hash))]
    require(all(len(r) == 3896 for r in ranks) and all(len(c) == 1948 for c in choices), "clocks")
    audit, totals = [], []
    for feed in FEEDS:
        rows = []
        for n in range(1948):
            d = (START + n * timedelta(hours=6)).strftime("%Y-%m-%dT%H:%MZ")
            detail = compare(ranks[0][feed, d], ranks[1][feed, d])
            require((detail["raw"], detail["new"]) == tuple(c[d,][feed] for c in choices), "choice mismatch")
            rows.append(dict(feed=feed, decision=d, **detail))
        totals.extend((summarize(feed, "full", rows), summarize(feed, "restart", rows[-488:])))
        audit.extend(rows)
    for name, table in (("Logic.csv", totals), ("Changes.csv", audit)):
        with (OUT / name).open("x", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(table[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(table)
        print(name, len(table), hashlib.sha256((OUT / name).read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ranks", required=True)
    parser.add_argument("--choices", required=True)
    args = parser.parse_args()
    run(args.ranks, args.choices)
