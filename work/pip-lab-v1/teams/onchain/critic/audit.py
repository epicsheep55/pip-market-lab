"""Offline cross-check of four public summaries. Run with Python 3.12 -B."""

from argparse import ArgumentParser
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
LOCK = {
    "Routes/Both/Review.json": "18bbd16c6c6770a0ba6d451d299b1b6fc003a347ac32858316692ff53e64e671",
    "Joint/Join.json": "4c7193dc5f5e01bb3d6dac3bf2f9f37ad5b97775af81772e20e12ddf2d03620d",
    "Readiness/Both/a.json": "eef71d5b7e62639c0942e95ce9d6455b55229698ff60370bfbf3ff1a2cbebc4f",
    "Readiness/Both/b.json": "8632dc83501c07142c0769595c647586a3434324961b2d7f95147d43e3cf9de4",
}


def require(condition, label):
    if not condition:
        raise ValueError(label)


def sources(root=None):
    inputs = []
    with ZipFile(HERE / "published.zip") as bundle:
        require(bundle.namelist() == list(LOCK), "input set")
        for path, expected in LOCK.items():
            require(bundle.getinfo(path).file_size < 50_000, "input size")
            data = bundle.read(path)
            require(sha256(data).hexdigest() == expected, path)
            if root is not None:
                require((root / path).read_bytes() == data, "original " + path)
            inputs.append(json.loads(data))
    return inputs


def check_group(name, data, signatures):
    episodes = data["episodes"]
    price, status = episodes["price"], episodes["status"]
    eligible, known = price["eligible"], price["seen"]
    positive, absent = price["positive"], price["missing"]
    late = status.get("time", 0)
    require(data["mints"] <= episodes["kept"] <= data["reviews"], "token counts")
    require(data["reviews"] == episodes["kept"] + episodes["skipped"], "repeats")
    require(episodes["kept"] == eligible + late == sum(status.values()), "right edge")
    require(known + absent == eligible and 0 <= positive <= known, "lost follow-ups")
    require(status["seen"] == known and status["absent"] == absent, "follow-up labels")
    bounds = [Fraction(v * 100, eligible) for v in (positive, positive + absent)]
    require(bounds == [Fraction(price[k]) for k in ("lower_positive", "upper_positive")], "bounds")
    # Published Readiness signatures have the Smart Money bit in the least significant place.
    # Published Routes strings put that same bit on the left.
    decoded = {int(s[::-1], 2): n["checks"] for s, n in data["route"]["signals"].items()}
    expected = {int(k): n for k, n in signatures.items()
                if (int(k).bit_count() >= 2) == (name == "aligned")}
    require(decoded == expected and sum(decoded.values()) == data["reviews"], "signal order")
    return {
        "reviews": data["reviews"], "distinct_mints": data["mints"],
        "smart_and_volume_reviews": sum(n for k, n in decoded.items() if k & 3 == 3),
        "repeats_removed": episodes["skipped"], "starts": episodes["kept"],
        "too_late": late, "eligible": eligible, "known_marks": known, "missing_marks": absent,
        "gross_positive": positive, "gross_positive_pct_bounds": [round(float(v), 4) for v in bounds],
    }, bounds


def check_joint(info, group):
    sets = info["groups"]
    all_, complete, incomplete = (sets[s] for s in ("all", "complete", "incomplete"))
    require(info["reviews"] == group["reviews"] and info["kept"] == group["starts"]
            and info["mints"] == group["distinct_mints"] and info["time"] == group["too_late"],
            "joint denominators")
    require(info["complete"] == group["two_way_reviews"], "opening estimates")
    for field, col in [("eligible", "eligible"), ("known", "known_marks"),
                       ("unseen", "missing_marks"), ("positive", "gross_positive")]:
        require(all_[field] == group[col] == complete[field] + incomplete[field]
                == sum(row[field] for row in info["by_reason"].values()), "joint " + field)
        require(complete[field] == sum(info["by_reason"][reason][field]
                                       for reason in ("cost", "full_impact")), "complete " + field)
    return {"two_way_eligible": complete["eligible"],
            "two_way_known_marks": complete["known"], "two_way_missing_marks": complete["unseen"],
            "two_way_positive_marks": complete["positive"],
            "two_way_at_archived_0.723662": complete["reference"]["fixed"]}


def audit(routes, join, first, second):
    require(len(routes) == 2 and first["end"] == second["begin"], "noncontiguous blocks")
    require(join["sample"] == "b" and (join["from_utc"], join["end_utc"]) ==
            (second["begin"], second["end"]), "joint window")
    output = {}
    for key, route, readiness in zip("ab", routes, (first, second), strict=True):
        base, cohort, stats = route["base"], route["intersection"], readiness["stats"]
        require(key == readiness["name"] == base["block"] == cohort["label"], "block order")
        require(base["zone"] == [readiness["begin"], readiness["end"]]
                and readiness["end"] > readiness["begin"], "clock")
        issues, whole = readiness["issues"], stats["whole"]
        removed = issues.get("duplicate", 0)
        require(issues["candidate_records"] - removed == base["total"] == whole["reviews"],
                "duplicate records")
        results, limits = {}, {}
        for name in ("aligned", "comparison"):
            group = cohort["groups"][name]
            results[name], limits[name] = check_group(name, group, stats["signature"])
            prices = group["route"]["all"]
            require(sum(v["checks"] for v in prices.values()) == group["reviews"], "route total")
            results[name]["two_way_reviews"] = sum(prices[k]["checks"] for k in ("cost", "full_impact"))
            if key == "b":
                require(join["public_reviews"] == whole["reviews"], "joint records")
                results[name].update(check_joint(join["cohorts"][name], results[name]))
        aligned, comparison = results["aligned"], results["comparison"]
        require(aligned["reviews"] == whole["through_two_plus"]
                and aligned["reviews"] + comparison["reviews"] == whole["through_holder"],
                "non-exhaustive strata")
        universe = stats["funnel_mints"]["holder"]
        overlap = aligned["distinct_mints"] + comparison["distinct_mints"] - universe
        require(0 <= overlap <= min(row["distinct_mints"] for row in results.values()),
                "impossible overlap")
        low, high = limits["aligned"]
        c_low, c_high = limits["comparison"]
        pair = base["groups"]["counts"]["all"]["pair"]["checks"]
        require(pair == sum(row["checks"] for row in route["detail"]["counts"]["signals"].values())
                >= aligned["smart_and_volume_reviews"], "Smart Money and volume")
        output[key] = {
            "candidate_records": issues["candidate_records"], "duplicate_rows_removed": removed,
            "reviews": base["total"], "smart_and_volume_reviews_all": pair,
            **results, "union_mints": universe, "shared_mints": overlap,
            "aligned_minus_comparison_outer_bounds_pp":
                [round(float(x), 4) for x in (low - c_high, high - c_low)],
        }
    return output


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--originals", action="store_true")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    report = audit(*sources(HERE.parents[4] / "outputs/Pip-Leap" if args.originals else None))
    target = HERE / "audit.json"
    if args.write:
        target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    require(json.loads(target.read_bytes()) == report, "audit results")
    print("Checked", sum(row["reviews"] for row in report.values()), "published reviews")
