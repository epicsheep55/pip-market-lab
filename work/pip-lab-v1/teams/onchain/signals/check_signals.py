"""Check anonymized voter totals and the two public encodings of joint signals."""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
BUNDLE_SHA = "66f7073403784c042417bb8dcb6e8d29d65ebc83cda64fa8495de70aa97f1dd2"
SEALS = {
    "Readiness": "b8a62376c990ec0e8f34c422d06c5fc5f323b60de51195880d4fb6b20db8a830",
    "Vetoes": "4e112939cbe722f79e221882e2739e6fe7a2da163a90d6e4067e9756021ce10b",
    "Routes": "25257c80b718a4472a38ad955cef05126bd1806c6b8e6ec59675d3e54ca6f6aa",
}
ROLES = {
    "smart": "WHALE_TRACKER", "volume": "VOLUME_ANALYST", "liquidity": "LIQUIDITY_WARDEN",
    "migrated": "MIGRATION", "rug": "RUG_GUARD", "risk": "MACRO_CHIEF",
    "x": "X_SENTIMENT", "telegram": "TG_SCANNER", "developer": "DEV_WATCHER",
}


def require(test, note):
    if not test:
        raise ValueError(note)


def checked(path, expected):
    require(path.resolve() == path and path.is_file(), path.name)
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == expected, path.name)
    return data


def sources(originals):
    bundle = checked(HERE / "public.zip", BUNDLE_SHA)
    with ZipFile(BytesIO(bundle)) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}

    def read(folder, name, expected):
        data = files[folder + "/" + name]
        require(hashlib.sha256(data).hexdigest() == expected, name)
        if originals:
            checked(HERE.parents[4] / "outputs/Pip-Leap" / folder / "Both" / name, expected)
        return data

    def source(folder, filename):
        manifest = read(folder, "SHA256SUMS.txt", SEALS[folder])
        hashes = {row[66:]: row[:64] for row in manifest.decode().splitlines()}
        return json.loads(read(folder, filename, hashes[filename]))
    return source


def decode(signature):
    # A decimal signature stores Smart Money first in the least significant bit.
    require(len(signature) == 4 and set(signature) <= {"0", "1"}, "invalid signature")
    return int(signature[::-1], 2)


def reconcile(r, v, q):
    s, tally, base = r["stats"], v["counts"], q["base"]
    require(r["name"] == v["block"] == base["block"] == q["intersection"]["label"], "block")
    require([r["begin"], r["end"]] == base["zone"] == [v["begin"], v["end"]], "window")
    n = s["whole"]["reviews"]
    require(r["issues"] == v["issues"], "input differences")
    dup = r["issues"].get("duplicate", 0)
    require(n == r["issues"]["candidate_records"] - dup == base["total"], "input total")
    require(n == sum(z["checks"] for z in tally["cross"].values()), "ballot total")
    require(set(tally["roles"]) <= set(ROLES.values()), "unknown voter")
    votes = {k: tally["roles"].get(role, {}).get("checks", 0) for k, role in ROLES.items()}
    total_yes = sum(int(k.split("_", 1)[0]) * z["checks"] for k, z in tally["cross"].items())
    require(sum(votes.values()) == total_yes, "unaccounted positive vote")
    for k in ("smart", "volume", "rug", "migrated"):
        require(votes[k] == s["whole"][k], "vote " + k)
    require(n == tally["base"]["macro_no"]["checks"] and votes["risk"] == 0, "risk")
    pair = base["groups"]["counts"]["all"]["pair"]["checks"]
    require(pair == sum(z["checks"] for z in q["detail"]["counts"]["signals"].values()), "pair")
    require(0 <= pair <= min(votes["smart"], votes["volume"]), "pair exceeds votes")
    masks = {}
    groups = q["intersection"]["groups"]
    require(set(groups) == {"aligned", "comparison"}, "signal groups")
    for group, data in groups.items():
        rows = data["route"]["signals"]
        require(sum(z["checks"] for z in rows.values()) == data["reviews"], "signature total")
        for bits, z in rows.items():
            mask = decode(bits)
            require(mask not in masks and (mask.bit_count() >= 2) == (group == "aligned"), "group")
            masks[mask] = z["checks"]
    require(masks == {int(k): v for k, v in s["signature"].items()}, "signature mismatch")
    require(sum(masks.values()) == s["whole"]["through_holder"], "holder subtotal")
    by_total = {i: sum(n for mask, n in masks.items() if mask.bit_count() == i) for i in range(5)}
    require(by_total == {i: s["factors"].get(str(i), 0) for i in range(5)}, "factor totals")
    aligned = by_total[2] + by_total[3] + by_total[4]
    require(aligned == s["whole"]["through_two_plus"] == groups["aligned"]["reviews"],
            "post-common threshold")
    def has(bits):
        return sum(n for mask, n in masks.items() if mask & bits == bits)
    require(has(3) <= pair and has(1) <= votes["smart"] and has(2) <= votes["volume"], "subset")
    def iso(sec):
        return datetime.fromtimestamp(sec, timezone.utc).isoformat()
    return dict(block=r["name"], begin=iso(r["begin"]), end_exclusive=iso(r["end"]),
                excluded_duplicate_rows=dup, reviews=n, mints=s["mints"], yes=votes,
                smart_and_volume=pair,
                after_common_checks=dict(reviews=has(0), smart=has(1), volume=has(2),
                                         smart_and_volume=has(3), strength=has(4), depth=has(8),
                                         volume_and_depth=has(10), two_or_more=aligned, all_four=has(15)))


def audit(originals=False):
    source = sources(originals)
    plan = source("Vetoes", "Plan.json")
    design = source("Readiness", "Inputs.json")
    require(plan["study"] == design["blocks"], "study windows")
    for name in ("agents/market.py", "agents/proof.py", "agents/risk.py", "core/models.py"):
        if originals:
            checked(HERE.parents[4] / "work/pip-leap/architecture/priority/offline" / name,
                    plan["app"][name])
        if name in design["app"]:
            require(plan["app"][name] == design["app"][name], "different voting rules")
    votes = source("Vetoes", "Counts.json")
    quotes = source("Routes", "Review.json")
    rows = []
    for name, window, v, q in zip(("a", "b"), plan["study"], votes, quotes, strict=True):
        readiness = source("Readiness", name + ".json")
        require(window == [readiness["begin"], readiness["end"]], "window")
        rows.append(reconcile(readiness, v, q))
    require(rows[0]["end_exclusive"] == rows[1]["begin"], "overlap or gap")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true", help="Write only the local summary")
    parser.add_argument("--originals", action="store_true", help="Also check workspace files and voter code")
    args = parser.parse_args()
    result = (json.dumps(audit(args.originals), indent=2) + "\n").encode()
    summary = HERE / "counts.json"
    if args.write:
        summary.write_bytes(result)
    require(result == summary.read_bytes(), "summary differs")
    print("Verified both windows, all market votes and joint signals.")
