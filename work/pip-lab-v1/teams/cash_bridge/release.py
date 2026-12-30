"""Validate all PIP-281 advance, partial, earnings, timing, main and independent records."""
import csv
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / "Release.json"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def blob(name):
    return json.loads((HERE / name).read_bytes())


def table(name):
    with (HERE / name).open(newline="", encoding="ascii") as f:
        return list(csv.DictReader(f))


def verify():
    assert sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and __debug__
    prior = {}
    if OUTPUT.exists():
        prior = blob("Release.json")
    folder = [p for p in HERE.rglob("*") if p.is_file() and p != OUTPUT]
    inventory = {p.relative_to(HERE).as_posix(): digest(p) for p in folder}
    link_count = verified = 0
    for f in HERE.rglob("*.md"):
        for link in re.findall(r"\]\(([^)]+)\)", f.read_text("utf8")):
            p = (f.parent / link).resolve()
            assert p == OUTPUT or p.exists(), (f, link)
            link_count += 1
    for name in ("Summary.json", "advance/Summary.json", "takehome/Summary.json",
                 "timing/Receipt.json", "partial/Receipt.json", "ViewCheck.json"):
        proof = blob(name)
        for f, expected in proof["files"].items():
            path = (Path(name).parent / f).as_posix()
            assert inventory[path] == expected, path
            verified += 1
        if "seal" in proof:
            assert proof["seal"] == inventory[(Path(name).parent / "Seal.json").as_posix()]
    review = {}
    for tag in ("Agreement", "TimingAgreement", "PartialAgreement", "FollowupAgreement"):
        ref = blob("independent/" + tag + ".json")
        assert not ref["failures"] and sum(ref["checked_fields"].values()) == ref["total_fields"]
        assert max(map(float, ref["max_abs_error"].values())) < .00001
        review[tag] = ref["total_fields"]
    assert sum(review.values()) == 9003600
    assert blob("independent/PartialAgreement.first.json")["failures"]
    timing = table("timing/Cases.csv")
    opening = [r for r in timing if r["deadline"] == "opening"]
    assert len(opening) == 5784 and sum(float(r["initial_reserve"]) == 4000 for r in opening) == 4820
    assert all(float(r["second_paid"]) < 4000 for r in opening)
    pairs = table("partial/Pairs.csv")
    assert len(pairs) == 336 and sum(float(r["fees_saved"]) > 0 for r in pairs) == 280
    assert sum(float(r["net_gain_difference"]) < 0 for r in pairs) == 49
    grid = [r for r in table("takehome/Thresholds.csv") if r["group"] == "all" and r["cost"] == "both"]
    assert len(grid) == 12 and all(r["bills_ok_first"] == "" for r in grid)
    main = table("Accounts.csv")
    assert len(main) == 1248 and all(float(r["first_12_gain"]) < 48000 for r in main)
    for r in main:
        supplied = float(r["supplied"])
        assert supplied == 40000 + 60 * int(r["contribution"])
        assert abs(float(r["phase_gain"]) + float(r["income"]) - float(r["paid"]) - float(r["wealth_change"])) < .00001
        assert abs(float(r["gain"]) + float(r["earned"]) + 40000 - float(r["paid"]) - float(r["final_wealth"])) < .00001
        assert abs(float(r["final_cash"]) + float(r["carry"]) + float(r["pending"]) + float(r["excess"]) - float(r["final_wealth"])) < .00001
    stats = dict(task="PIP-281", utc=prior.get("utc", dt.datetime.now(dt.timezone.utc).isoformat()),
                 lead="cash_bridge", other_owners=["partial", "timing", "independent"],
                 scope="Shared historical alternatives, no independently observed future, no real orders",
                 verified_links=link_count, nested_output_hashes=verified, independent_values=review,
                 independent_total=sum(review.values()), independent_legacy_fields=90060,
                 main_accounts=len(main), independent_reconciliation="independent/Review.md",
                 offline_view_interactions=blob("ViewCheck.json")["interactions"], visual_check=False,
                 evidence=inventory)
    if not OUTPUT.exists():
        with OUTPUT.open("x", encoding="ascii", newline="\n") as out:
            json.dump(stats, out, sort_keys=True, indent=2, allow_nan=False)
            out.write("\n")
    assert stats == blob("Release.json")
    print("PIP-281 verified", len(inventory), "files,", link_count, "links,", digest(OUTPUT))


if __name__ == "__main__":
    verify()
