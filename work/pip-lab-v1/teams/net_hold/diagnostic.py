"""Retrospective bound on repeat fees. The trade calendar stays fixed."""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from record import (TEAM, digest, files, raw, read, record, require, save_once,
                    validate_runtime)

PARENT = "8e8539855deebefb69cf0a313154780e701d6bd6eb7b3103f6625c42c5e55bab"


def gross(row):
    return math.floor(row[5] * row[6]) - row[5]


def flag(rows):
    included = set()
    for i, (first, second) in enumerate(zip(rows, rows[1:])):
        if first[1] == second[1]:
            included.update((i, i + 1))
    return sorted(included)


def evaluate(base, treatment):
    old = base["trades"]
    candidates = {(r[1], r[2], r[3]): r for r in treatment["trades"]}
    waived = flag(old)
    relief = sum(gross(old[i]) - old[i][7] for i in waived)
    require(0 <= relief <= base["gross"] - base["net"], "relief")
    matches, seen = [], set()
    for first, second in zip(old, old[1:]):
        symbol = first[1]
        if symbol != second[1]:
            continue
        item = candidates.get((symbol, first[2], second[3]))
        if not item:
            continue
        require(first[0] not in seen and second[0] not in seen, "overlapping matches")
        seen.update((first[0], second[0]))
        change = item[7] - first[7] - second[7]
        gross_change = gross(item) - gross(first) - gross(second)
        matches.append(dict(symbol=symbol, first_entry=first[2], first_sale=first[3],
                            next_entry=second[2], final_sale=second[3],
                            seconds_exposed_in_gap=second[2] - first[3],
                            nets=[first[7], second[7], item[7]],
                            net_delta=change, gross_delta=gross_change, saved=change-gross_change))
    total = sum(r["net_delta"] for r in matches)
    change = treatment["net"] - base["net"]
    return dict(n=len(old), eligible=len(waived), net=base["net"], relief=relief,
                ceiling=base["net"] + relief, waived_indices=waived,
                charges=base["fixed"] + base["proportional"], matched_count=len(matches),
                matched_net_change=total, matched_gross_change=sum(r["gross_delta"] for r in matches),
                matched_charges_saved=sum(r["saved"] for r in matches), matched=matches,
                other_net_change=change - total, net_change=change)


def pins():
    require(digest(raw(TEAM / "Receipt.json")) == PARENT, "primary receipt")
    require(files(["Accounts.json"])["Accounts.json"] == read(TEAM / "Receipt.json")["hashes"]["Accounts.json"],
            "primary ledgers")
    require(flag([[i, s] for i, s in enumerate("AAABBCA")]) == [0, 1, 2, 3, 4], "overlaps")
    require(not flag([[i, s] for i, s in enumerate("ABCA")]), "separated")
    require(flag([]) == [] and flag([[0, "A"]]) == [], "trivial")
    return files(["Diagnostic.md", "diagnostic.py", "Receipt.json", "Accounts.json"])


def main():
    validate_runtime()
    frozen = pins()
    if sys.argv[1:] == ["seal"]:
        save_once("DiagnosticSeal.json", dict(sources=frozen))
        return
    require(len(sys.argv) == 3 and sys.argv[1] in ("make", "repeat"), "diagnostic mode")
    require(digest(raw(TEAM / "DiagnosticSeal.json")) == sys.argv[2]
            and read(TEAM / "DiagnosticSeal.json")["sources"] == frozen, "diagnostic pin")
    data = read(TEAM / "Accounts.json")
    outputs = {}
    for k, base in data.items():
        if not k.endswith("/baseline"):
            continue
        key = k.rsplit("/", 1)[0]
        outputs[key] = evaluate(base, data[key + "/persist"])
    require(len(outputs) == 15, "coverage")
    print("FeeRelief.json", record("FeeRelief.json", outputs, sys.argv[1] == "make"))
    for key, v in outputs.items():
        print(key, v["eligible"], v["relief"], v["ceiling"], v["matched_count"],
              v["matched_net_change"], v["other_net_change"])


if __name__ == "__main__":
    main()
