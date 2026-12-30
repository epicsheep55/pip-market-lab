"""Link the two past-endpoint checks to the actual status of the same reviews."""
import argparse
import csv
import hashlib
import runpy
from collections import Counter
from pathlib import Path


OUT = Path(__file__).resolve().parent
ROOT = OUT.parent
SCRIPT = OUT / "concentration.py"
if hashlib.sha256(SCRIPT.read_bytes()).hexdigest() != "b4727603e13e612c403b2be65e4b0f8c54e924c18b68c3000a348e298e3e1222":
    raise ValueError("concentration routine changed")
audit = runpy.run_path(str(SCRIPT))["base"]
require, ledger = audit["require"], audit["lib"]


def partition(left, right, changes):
    pairs = Counter()
    for old, new, diagnosis in zip(left, right, changes, strict=True):
        require(old["decision"] == new["decision"] == diagnosis["decision"], "decision")
        require(old["symbol"] == diagnosis["raw"] and new["symbol"] == diagnosis["new"], "nomination")
        for item in (old, new):
            require(item["status"] in (audit["STATUSES"] if item["symbol"] else ("blank",)), "status")
        keep = diagnosis["base"] == diagnosis["extra"] == "pass"
        require(new["symbol"] == (old["symbol"] if keep else ""), "veto")
        require(bool(old["symbol"]) == (diagnosis["base"] != "blank" and diagnosis["extra"] != "blank"),
                "candidate")
        pairs[diagnosis["base"], diagnosis["extra"], old["status"], new["status"]] += 1
    return pairs


def verify_counts(pairs, summary):
    for side, i in (("old", 2), ("new", 3)):
        for state in ("blank", *audit["STATUSES"]):
            require(sum(n for k, n in pairs.items() if k[i] == state) == int(summary[side+"_"+state]),
                    f"bad {side} {state} count")
    shared = pairs["pass", "pass", "bought", "bought"]
    vetoed = sum(n for (a, b, s, t), n in pairs.items() if s == "bought" and t == "blank")
    require(shared == int(summary["both_funded"]), "shared purchases")
    require(vetoed == int(summary["funded_old_only_changed"]), "lost purchases")
    require(int(summary["funded_new_only_changed"]) == 0, "unexpected new pick")
    for key, s, t in (("new_only_former_busy", "busy", "bought"), ("old_only_now_busy", "bought", "busy")):
        require(pairs["pass", "pass", s, t] == int(summary[key]), key)


def run(agreement, changes, r47):
    ledger["verify"](ROOT, "Agreement.json", agreement)
    ledger["verify"](audit["RAW"], "Agreement.json", audit["RAW_RELEASE"])
    def load(name, digest):
        require(hashlib.sha256((OUT/name).read_bytes()).hexdigest() == digest, "pinned " + name)
        with (OUT/name).open(encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream))
    old, new = [ledger["groups"](folder, "Reviews.csv") for folder in (audit["RAW"], ROOT)]
    records = load("Changes.csv", changes)
    summaries = {(row["window"], row["feed"], row["micro"]): row for row in load("R47.csv", r47)}
    require(len(summaries) == 8 and len(records) == 3896, "input totals")
    output = []
    for case in ledger["CASES"]:
        window, feed, micro = case
        selected = [r for r in records if r["feed"] == feed]
        if window == "restart":
            selected = selected[-488:]
        pairs = partition(old.pop(case), new.pop(case), selected)
        verify_counts(pairs, summaries.pop(case))
        for (a, b, s, t), n in sorted(pairs.items()):
            output.append(dict(window=window, feed=feed, micro=micro, base=a, extra=b,
                               old_status=s, new_status=t, reviews=n))
    require(sum(r["reviews"] for r in output) == 4*(1948+488), "review totals")
    path = OUT/"Veto.csv"
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(output[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(output)
    print(path.name, len(output), hashlib.sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for option in ("--agreement", "--changes", "--r47"):
        cli.add_argument(option, required=True)
    args = cli.parse_args()
    run(args.agreement, args.changes, args.r47)
