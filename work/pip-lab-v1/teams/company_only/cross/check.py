"""PIP-287. Reconcile precomputed counts and explain the two year-pair denominators."""
import collections
import csv
import hashlib
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RECEIPT = "ba2cced099433c62aac5ab6740fdecee0a9a9380a0a5b3dea5590885ebb48f96"


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def read(name):
    with (HERE / name).open(encoding="ascii", newline="") as stream:
        return list(csv.DictReader(stream))


def before(month):
    return str(int(month[:4]) - 1) + month[4:]


def run():
    assert sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and sys.flags.no_site and sys.flags.isolated
    assert sha(HERE / "Evidence.json") == RECEIPT
    e = json.loads((HERE / "Evidence.json").read_bytes())
    assert sha(HERE / "Seal.json") == e["seal"]
    for k, v in e["sha256"].items():
        assert sha(HERE / k) == v
    buckets = collections.defaultdict(list)
    rows = read("Outcomes.csv")
    for x in rows:
        buckets[x["cost"], x["start"], x["months"]].append(x)
    counts = 0
    starts = read("Starts.csv")
    for row in starts:
        c = row["cost"]
        names = e["excluded"][row["group"]]
        bucket = buckets[c, row["start"], row["months"]]
        ordered = sorted([r for r in bucket if r["ticker"] not in names], key=lambda i: int(i["rank"]))
        n = int(row["months"])
        goal = 40000 + n * 4000
        assert len(ordered) == int(row["eligible"])
        assert row["leaders"] == "+".join(r["ticker"] for r in ordered[:5])
        assert row["ranking_base"] < row["prior_first"] <= row["signal"] < row["entry"] < row["end"]
        assert not row["next_entry"] or row["end"] < row["next_entry"] < row["next_end"]
        hit = [i for i in ordered if float(i["cash"]) >= goal]
        prior = [i for i in ordered if float(i["prior_cash"]) >= 88000]
        pair = [i for i in ordered if i["next_cash"]]
        passed = [i for i in pair if float(i["next_cash"]) >= 88000]
        loss = [i for i in ordered if float(i["cash"]) < 40000]
        assert len(hit) == int(row["hits"]) and len(prior) == int(row["prior_hits"])
        assert len(pair) == int(row["paired"]) and len(passed) == int(row["paired_second_hits"])
        assert len(loss) == int(row["losses"])
        assert sum(i in hit for i in prior) == int(row["prior_hits_now_hit"])
        assert sum(i in loss for i in prior) == int(row["prior_hits_now_loss"])
        assert sum(i in hit for i in pair) == int(row["paired_first_hits"])
        assert sum(i in hit for i in passed) == int(row["paired_both"])
        assert sum(i in hit for i in ordered[:5]) == int(row["top_hits"])
        assert sum(i in loss for i in ordered[:5]) == int(row["top_losses"])
        assert sum(i in hit and i in passed for i in ordered[:5]) == int(row["top_paired_both"])
        counts += 1
    one = [r for r in rows if r["cost"] == "standard" and r["months"] == "12"]
    pair_first = [r for r in one if r["next_cash"] and float(r["cash"]) >= 88000]
    leader_hit = [r for r in one if int(r["rank"]) <= 5 and float(r["cash"]) >= 88000]
    leader_follow = [r for r in pair_first if int(r["rank"]) <= 5]
    repeats = [r for r in pair_first if float(r["next_cash"]) >= 88000]
    seen = {(r["start"], r["ticker"]) for r in one}
    only_pre2016 = [r for r in one if r["start"][:4] == "2016"]
    later_new = [r for r in one if r["start"][:4] != "2016" and (before(r["start"]), r["ticker"]) not in seen]
    paired_prior = [r for r in one if (before(r["start"]), r["ticker"]) in seen]
    def totals(frame):
        return dict(observations=len(frame), prior_hits=sum(float(r["prior_cash"]) >= 88000 for r in frame),
                    current_hits=sum(float(r["cash"]) >= 88000 for r in frame),
                    both=sum(min(float(r["prior_cash"]), float(r["cash"])) >= 88000 for r in frame))
    assert totals(paired_prior)["both"] == len(repeats)
    assert totals(paired_prior)["prior_hits"] == len(pair_first)
    assert len(one) == len(only_pre2016) + len(later_new) + len(paired_prior)
    return dict(receipt=RECEIPT, calculation=sha(Path(__file__)), starts_checked=counts,
                standard_12m=dict(current_starts_2016=totals(only_pre2016),
                    both_years_eligible_in_sample=totals(paired_prior), later_newly_eligible=totals(later_new),
                    all_starts=totals(one), first_year_hits_without_followup=totals(one)["current_hits"]-len(pair_first),
                    leader_hits_by_ticker=collections.Counter(r["ticker"] for r in leader_hit),
                    leader_hits_with_followup=len(leader_follow),
                    leader_hits_then_lost=sum(float(r["next_cash"]) < 40000 for r in leader_follow),
                    leader_hits_next_median=statistics.median(float(r["next_cash"]) for r in leader_follow),
                    leader_hits_then_hit=sum(float(r["next_cash"]) >= 88000 for r in leader_follow),
                    repeat_starts_by_ticker={t:[r["start"] for r in repeats if r["ticker"] == t]
                                             for t in sorted({r["ticker"] for r in repeats})}))


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("assertions required")
    result = (json.dumps(run(), sort_keys=True, allow_nan=False, indent=2) + "\n").encode("ascii")
    out = HERE / "Checks.json"
    assert out.resolve() == out
    if not out.exists():
        with out.open("xb") as stream:
            stream.write(result)
    assert out.read_bytes() == result
    print(sha(out))
