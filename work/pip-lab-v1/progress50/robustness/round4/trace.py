"""Full-calendar Omit jump nomination trace only. No trade simulation."""
from collections import Counter
import csv
import io
import json
from pathlib import Path
from runpy import run_path
import sys


HERE = Path(__file__).resolve().parent
P50 = HERE.parents[1]
OMIT, RULE = "ZEC", "robustness/omit_jump"
sys.path.insert(0, str(P50))
from common import data, hashed, load_rule, sha, v


def classify(before, after):
    if before == after:
        return "same_pick" if before else "both_empty"
    if before == OMIT:
        return "zec_to_other" if after else "zec_to_empty"
    if before:
        return "other_to_other" if after else "other_to_empty"
    return "empty_to_other"


def build():
    leave = P50 / "leaveout"
    assert hashed(leave / "Receipt.json") == data(leave / "Agreement.json")["source"]
    receipt = data(leave / "Receipt.json")
    assert hashed(leave / "Sealed.json") == receipt["seal"]
    pins = data(leave / "Sealed.json")
    for f in ("Freeze.json", "Agreement.json", "robustness/round3/nominations.py"):
        assert hashed(P50 / f) == pins["progress50/" + f]
    assert hashed(P50 / "common.py") == data(P50 / "Freeze.json")["shared"]["common.py"]
    assert hashed(P50 / "Screen.json") == data(P50 / "Agreement.json")["sha"]["Screen.json"]
    assert hashed(P50 / "Nominated.json") == data(P50 / "Screen.json")["nominated"]
    source = data(P50 / "Nominated.json")
    assert hashed(P50 / "Nominations.csv") == source["source"]
    rank_without = run_path(str(P50 / "robustness/round3/nominations.py"))["rank_without"]
    choose = load_rule(RULE, data(P50 / "Freeze.json")["rules"][RULE])
    old = {"original": [], RULE: []}
    with (P50 / "Nominations.csv").open(encoding="ascii", newline="") as f:
        for row in csv.DictReader(f):
            if row["rule"] in old:
                old[row["rule"]].append((row["decision_utc"], row["symbol"] or None))
    left, right = v.WINDOWS["all"]
    start = left - 168 * v.H
    prices = {}
    for s in v.TICKERS:
        file = P50.parent / "venue_public" / (s + ".csv")
        assert hashed(file) == source["archive"][s]
        series = []
        with file.open(encoding="ascii", newline="") as f:
            for row, t in zip(csv.DictReader(f), range(start, right, v.H), strict=True):
                assert int(row["epoch"]) == t
                series.append(float(row["close"]))
        assert min(series) > 0
        prices[s] = tuple(series)

    keys = ("same_pick", "both_empty", "zec_to_other", "zec_to_empty",
            "other_to_other", "other_to_empty", "empty_to_other")
    totals = Counter(dict.fromkeys(keys, 0))
    causes, moves = Counter(), Counter()
    after = {"original": [], RULE: []}
    events = io.StringIO(newline="")
    log = csv.writer(events, lineterminator="\n")
    log.writerow("decision_utc rising7 rising6 regime7 regime6 nominee7 nominee6 pick7 pick6 change".split())
    for i, d in enumerate(range(left, right, 6 * v.H)):
        stamp = v.iso(d)
        j = (d - start) // v.H
        history = {s: series[j-168:j] for s, series in prices.items()}
        assert all(len(p) == 168 for p in history.values())
        features = {s: v.features(p) for s, p in history.items()}
        a, regime7, rising7 = v.rank(features)
        b = rank_without(features, OMIT)
        reference, regime6, rising6 = v.rank(features, OMIT)
        assert b == reference and b != OMIT
        p, q = choose(history, a), choose(history, b)
        assert (stamp, a) == old["original"][i] and (stamp, p) == old[RULE][i]
        assert q in (None, b) and p in (None, a)
        after["original"].append(b or "")
        after[RULE].append(q or "")
        kind = classify(p, q)
        totals[kind] += 1
        if p != q:
            log.writerow((stamp, rising7, rising6, regime7, regime6, a, b, p, q, kind))
            moves[f"{p or 'empty'} to {q or 'empty'}"] += 1
            if kind == "empty_to_other":
                causes[f"new after {regime7} ({a or 'no raw nominee'}) to {regime6}"] += 1
            elif kind == "zec_to_empty":
                causes["lost ZEC, alternate failed weekly filter" if b else "lost ZEC, no raw nominee"] += 1

    paths = {}
    for name, seq in after.items():
        key = "full|ZEC|" + name
        assert len(seq) == len(old[name]) == source["times"] == 2056
        digest = sha(",".join(seq).encode("ascii"))
        assert digest == receipt["assignments"][key]
        assert sum(map(bool, seq)) == receipt["nonempty"][key]
        paths[name] = dict(usual=sum(bool(n) for _, n in old[name]), without_zec=sum(map(bool,seq)),
                           without_zec_sha256=digest)
        assert paths[name]["usual"] == source["nonempty"][name]
    assert sum(totals.values()) == 2056
    assert sum(moves.values()) == 2056 - totals["same_pick"] - totals["both_empty"]
    raw = events.getvalue().encode("ascii")
    info = dict(reviews=sum(totals.values()), paths=paths, transitions=dict(totals),
                changed=sum(moves.values()), moves=dict(moves), causes=dict(causes),
                changes_sha256=sha(raw))
    return raw, (json.dumps(info, sort_keys=True, indent=2) + "\n").encode("ascii")


if __name__ == "__main__":
    assert sys.argv[1:] in (["record"], ["verify"])
    changes, counts = build()
    for name, content in (("Changes.csv", changes), ("Counts.json", counts)):
        if sys.argv[1] == "record":
            with (HERE / name).open("xb") as out:
                out.write(content)
        assert (HERE / name).read_bytes() == content
    print(counts.decode("ascii"))
