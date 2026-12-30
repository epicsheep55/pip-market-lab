"""Independent reviewer. Read only the sealed public material and emit aggregate counts."""
import csv
import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from fractions import Fraction
from itertools import groupby, pairwise
from pathlib import Path

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
ROOT = HERE.parents[4]
SEAL = "e9144fce240c452400d9c08381d62ed4c4e7ebb2dae3a3dd17ea3021ebec5073"
QUOTES = {
    "d77cf5c8a1c79d6b78408a3f545dea88441790fb0245268398f1d09455e29b18": "WSOL",
    "f249bbf137c2e667140519a7e8db0c5ff45a3cb7ad0b26a5ab828657a6c83e24": "USDC",
}
TRACK = ("utc", "price_utc", "cycle", "mint", "pair", "dex", "quote", "route",
         "open_price", "original_size", "initial_margin", "both_risks", "original_approval")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def ts(s):
    return int(datetime.fromisoformat(s).timestamp())


def get_rows(path):
    # Filter using the four public cohort flags before taking any measurements.
    with path.open(encoding="utf-8-sig", newline="") as f:
        for record in csv.DictReader(f):
            if (record["study"], record["reference_only"], record["minutes"], record["group"]) != (
                    "Later", "yes", "15", "all"):
                continue
            yield {k: record[k] for k in TRACK}


def simple_counts(rows):
    return {"n": len(rows), "yes": sum(int(r["yes"]) for r in rows),
            "mints": len({r["mint"] for r in rows}), "cycles": len({r["cycle"] for r in rows})}


def count_pairs(pairs):
    w = sum(x["yes"] and not y["yes"] for x, y in pairs)
    l = sum(y["yes"] and not x["yes"] for x, y in pairs)
    return {"pairs": len(pairs), "wins": w, "losses": l, "ties": len(pairs)-w-l,
            "mints": len({z["mint"] for pair in pairs for z in pair})}


def analyse(rows, key, group):
    # Deduplication by first token is across known sides in each half.
    seen = set()
    slots = set()
    strict = set()
    out = {}
    for half in (0, 1):
        xs = [r for r in rows if r["half"] == half]
        known = [r for r in xs if r[key] in group]
        first = {}
        for r in known:
            first.setdefault(r["mint"], r)
        counts = {}
        for side in group:
            counts[side] = {
                "all": simple_counts([r for r in known if r[key] == side]),
                "first": simple_counts([r for r in first.values() if r[key] == side]),
                "unseen": simple_counts([r for r in known if r[key] == side and r["mint"] not in seen]),
            }
        pairs, spaced, unique = [], [], []
        for _, scan in groupby(known, lambda r: r["cycle"]):
            picks = {}
            for r in sorted(scan, key=lambda r: r["market"]):
                picks.setdefault(r[key], r)
            if len(picks) < 2:
                continue
            a, b = (picks[side] for side in group)
            pairs.append((a, b))
            slot = a["time"] // 900
            assert slot == b["time"] // 900
            if slot in slots:
                continue
            slots.add(slot)
            spaced.append((a, b))
            if strict & {a["mint"], b["mint"]}:
                continue
            strict.update([a["mint"], b["mint"]])
            unique.append((a, b))
        out[str(half+1)] = {
            "unknown": simple_counts([r for r in xs if r[key] not in group]),
            "groups": counts,
            "paired": count_pairs(pairs), "spaced": count_pairs(spaced),
            "strict": count_pairs(unique)
        }
        seen.update(r["mint"] for r in xs)
    return out


def main_study(src):
    allrows = list(get_rows(src))
    start = ts("2026-12-24T18:00:00+00:00")
    assert all(start <= ts(r["utc"]) < start + 10900 for r in allrows)
    xs = [r for r in allrows if ts(r["utc"]) < start+10800]
    xs.sort(key=lambda r: (int(r["cycle"]), r["mint"]))
    assert len({(r["cycle"], r["mint"]) for r in xs}) == len(xs)
    for r in xs:
        r["time"] = ts(r["utc"])
        r["cycle"] = int(r["cycle"])
        assert 0 <= r["time"]-ts(r["price_utc"]) <= 90 and Decimal(r["open_price"]) > 0
        assert r["dex"] in ("raydium", "pumpswap")
        assert all(r[k] in ("yes", "no") for k in ("route", "both_risks", "original_approval"))
        r["yes"] = r["route"] == "yes"
        r["currency"] = QUOTES[hashlib.sha256(r["quote"].encode()).hexdigest()]
        r["market"] = (r["mint"], r["pair"], r["dex"], r["quote"])
        assert all(r["market"])
        r["half"] = int(r["time"] >= start+5400)
    for p, q in pairwise(xs):
        assert (p["time"] == q["time"] if p["cycle"] == q["cycle"] else p["time"] < q["time"])
    # Brute-force, exact backward search independent of a cached last-seen implementation.
    for idx, r in enumerate(xs):
        assert all(r["time"]-q["time"] >= 1020 for q in xs[:idx] if q["mint"] == r["mint"])
        prior = [q for q in xs if q["market"] == r["market"] and
                 q["cycle"] < r["cycle"] and 0 < r["time"]-q["time"] <= 3600]
        r["past"] = max(prior, key=lambda q: q["time"])["route"] if prior else "unknown"
    for r in xs:
        assert not r["original_size"] and not r["initial_margin"]
        assert r["both_risks"] == r["original_approval"] == "no"
    x, y = [{r["mint"] for r in xs if r["half"] == side} for side in [0, 1]]
    # Additional challenge. Are the two descriptive cuts independently informative?
    cells = {}
    for dex in ("pumpswap", "raydium"):
        for quote in ("USDC", "WSOL"):
            cells[dex + "_" + quote] = simple_counts(
                [r for r in xs if r["dex"] == dex and r["currency"] == quote])
    positives = {r["mint"] for r in xs if r["yes"]}
    removal = sorted(sum(r["yes"] for r in xs if r["mint"] != m) for m in positives)
    return {
        "admitted": len(allrows), "excluded_tail": len(allrows)-len(xs), "whole": simple_counts(xs),
        "half_counts": [simple_counts([r for r in xs if r["half"] == s]) for s in (0, 1)],
        "mint_overlap": len(x & y), "unseen_later": len(y-x),
        "prior": analyse(xs, "past", ("yes", "no")),
        "venue": analyse(xs, "dex", ("raydium", "pumpswap")),
        "currency": analyse(xs, "currency", ("USDC", "WSOL")),
        "both_risks": 0, "original_approval": 0, "size_shown": 0, "initial_margin_shown": 0,
        "challenge": {"cross_table": cells, "unique_positive_mints": len(positives),
                      "remaining_yes_remove_one_positive_mint": removal}
    }


def impacts(src):
    assert not (set(src) - {"cost", "full_impact", "impact_entry", "incomplete_entry",
                           "overlap_entry", "overlap_exit", "unsupported_entry", "unsupported_exit"})
    complete = src["full_impact"] + src["cost"]
    return {
        "n": sum(src.values()), "complete": complete, "after_impact": src["cost"],
        "after_cost": 0, "other": sum(src.values())-complete, "reasons": src,
    }


def second_study(reviews, joined):
    raw = json.loads(reviews.read_bytes())
    jj = json.loads(joined.read_bytes())
    assert jj["from_utc"] == ts("2026-12-27T04:25:00+00:00")
    assert jj["end_utc"] == ts("2026-12-27T15:05:00+00:00")
    assert [x["intersection"]["label"] for x in raw] == ["a","b"]
    result = {"a": {}, "b": {}, "b_spaced": {}}
    for packet in raw:
        letter = packet["intersection"]["label"]
        for side, data in packet["intersection"]["groups"].items():
            a = data["route"]
            assert not a["risk"] and not a["both"]
            reasons = {k: b["checks"] for k,b in a["all"].items()}
            counts = impacts(reasons)
            assert counts["n"] == data["reviews"]
            s = data["episodes"]
            assert s["skipped"] + s["kept"] == data["reviews"]
            late = s["kept"] - s["price"]["eligible"]
            assert sum(s["status"].values()) == s["kept"] and s["status"].get("time", 0) == late
            counts.update({"mints": data["mints"], "kept": s["kept"], "censored": late})
            result[letter][side] = counts
            if letter == "a":
                continue
            j = jj["cohorts"][side]
            assert reasons == j["sources"] and j["complete"] == counts["complete"]
            assert j["mints"] == data["mints"] and j["reviews"] == data["reviews"]
            narrow = impacts({k: z["eligible"] for k,z in j["by_reason"].items()})
            assert narrow["n"] == j["kept"] - j["time"] == counts["kept"] - counts["censored"]
            assert narrow["complete"] == j["groups"]["complete"]["eligible"]
            assert narrow["other"] == j["groups"]["incomplete"]["eligible"]
            for name in ["aligned", "fixed", "unknown"]:
                z = sum(j["by_reason"][r]["reference"][name] for r in ["cost", "full_impact"])
                assert z == j["groups"]["complete"]["reference"][name]
            narrow["size_flags"] = j["groups"]["complete"]["reference"]
            narrow["size_flags_with_later_mark"] = j["groups"]["complete"]["priced_reference"]
            result["b_spaced"][side] = narrow
    for subset, source in result.items():
        aligned = source["aligned"]
        control = source["comparison"]
        source["gaps_pp"] = {k: round(float(100*(Fraction(aligned[k],aligned["n"])
                                 - Fraction(control[k],control["n"]))),6)
                             for k in ("complete","after_impact","after_cost")}
    return result


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    assert digest(STUDY/"seal.json") == SEAL
    s = json.loads((STUDY/"seal.json").read_bytes())
    assert digest(STUDY/"Plan.md") == s["plan_sha256"]
    for name, expected in s["sources_sha256"].items():
        assert digest(ROOT/name) == expected
    leap = ROOT / "outputs/Pip-Leap"
    result = {
        "seal": SEAL, "checks": digest(HERE/"Checks.md"), "review": digest(Path(__file__)),
        "dec24": main_study(ROOT/"outputs/Pip-Strategy-Trials/Price-coverage.csv"),
        "dec26_27": second_study(leap/"Routes/Both/Review.json", leap/"Joint/Join.json")
    }
    contents = json.dumps(result, sort_keys=True, indent=2).encode()+b"\n"
    evidence = HERE/"counts.json"
    if evidence.exists():
        assert evidence.read_bytes() == contents
    else:
        with evidence.open("xb") as f:
            f.write(contents)
    print("Independent aggregate checks passed. Receipt", digest(evidence))


if __name__ == "__main__":
    run()
