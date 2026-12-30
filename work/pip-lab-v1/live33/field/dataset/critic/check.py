"""Anonymous ballot arithmetic only. No original voter or candidate identities.

The first adverse fixture claims three matched candidates and only 35 ballots,
without recording a hold. The follow-up preserves all visible counts and every
voter's total appearances by swapping two anonymous NO votes across rows.
Two rows then contain duplicates. Neither total ballots nor per-row lengths
independently prove voter uniqueness. A reported match likewise cannot be
recomputed without the original evidence and independent row commitment.
"""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path


BASE = Path(__file__).resolve().parents[3] / "operator"
PINS = {
    "First.json": "ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517",
    "ready.json": "6cedb76daab5af1edcda971cf12a08637c4fcc6ad728be8a058e3c1318509ac3",
    "screens/17738.json": "060a7ec875e2b32fa64526a41b89e37f5e7745093a59bd8d93d0aee35cc1b57d",
}
ROLES = ("MIGRATION", "RUG_GUARD", "MACRO_CHIEF")
OPTIONAL = {"reference", "matched", "unmatched", "risk_yes", "preliminary",
            "cost_veto", "pair_50", "pair_82", "fresh_rows", *ROLES}
CORE = {"approved", "entered", "ballots", "maximum_yes"}


def need(ok, label):
    if not ok:
        raise ValueError(label)


def count(x):
    need(type(x) is int and x >= 0, "bad count")
    return x


def check(screen):
    """Check one anonymous screen. Legitimate explicitly held cases stay held."""
    need(type(screen) is dict and type(screen.get("counts")) is dict and
         type(screen.get("row_counts")) is dict, "bad projection")
    counts, rows = screen["counts"], screen["row_counts"]
    n = count(counts.get("candidates"))
    need(n <= 3 and type(screen.get("projected")) is bool, "population")
    need(set(rows) <= CORE | OPTIONAL and (CORE <= rows.keys() if n else not rows), "counter schema")
    r = Counter({k: count(value) for k, value in rows.items()})
    matched, lost = r["matched"], r["unmatched"]
    need(matched + lost == n and (not matched or set(ROLES) <= rows.keys()), "candidate partition")
    wrong_total = r["ballots"] != 12 * n
    visible_holds = int(bool(lost)) + int(wrong_total) + int(not screen["projected"])
    need(visible_holds <= count(counts.get("holds")) <= visible_holds + 3, "missing hold")
    need(count(counts.get("workers")) <= 12, "worker count")
    need(r["entered"] <= r["approved"] <= n and r["reference"] <= n, "decision counts")
    highest = r["maximum_yes"]
    need(highest <= 12 and (not r["approved"] or highest >= 10), "maximum yes")
    yes = [r[name] for name in ROLES]
    need(max(yes) <= matched and sum(yes) <= matched * highest, "role capacity")
    need(r["risk_yes"] <= min(yes[1], yes[2], r["ballots"] // 12)
         and r["preliminary"] <= min(yes[0], r["risk_yes"]), "safety nesting")
    need((not r["risk_yes"] or highest >= 2) and
         (not r["preliminary"] or highest >= 3), "minimum affirmative votes")
    need(r["approved"] <= r["risk_yes"] + lost, "approval without risk evidence")
    pairs = min(count(counts.get("complete")), matched)
    need(counts["complete"] <= n and r["pair_50"] + r["pair_82"] <= pairs and
         r["fresh_rows"] <= pairs, "pair count")
    return {"candidates": n, "ballots": r["ballots"], "reported_matches": matched,
            "reported_unmatched": lost, "ballot_total_agrees": not wrong_total,
            "visible_holds": visible_holds, "reference": r["reference"],
            "approved": r["approved"], "entered": r["entered"],
            "risk_yes": r["risk_yes"], "preliminary": r["preliminary"],
            "independent_voter_identity": False, "independent_evidence_identity": False}


def read(path):
    raw = (BASE / path).read_bytes()
    need(sha256(raw).hexdigest() == PINS[path], "first receipt changed")
    return json.loads(raw)


def reconcile(first, ready, screen):
    result = check(screen)
    n = result["candidates"]
    need(first["cycle"] == ready["first_observed_cycle"] == ready["cycle"] == screen["cycle"]
         and first["published"] == screen["at"], "first publication")
    need(first["approved"] == result["approved"] and
         all(first[k] == screen[k] for k in ("failed", "skipped")), "first decisions")
    # now_ms differs by observer. Compare population and status, not read time.
    need({k: v for k, v in first["counts"].items() if k != "now_ms"} ==
         {k: v for k, v in screen["counts"].items() if k != "now_ms"}, "first counts")
    for vector in (first["vote_counts"], ready["ballots"]):
        need(type(vector) is list and len(vector) == n and
             all(count(value) == 12 for value in vector) and sum(vector) == result["ballots"],
             "per-candidate ballot count")
    return result


def first():
    return reconcile(read("First.json"), read("ready.json"), read("screens/17738.json"))


def followup():
    # Synthetic ordinals only. The first three slots represent the three visible roles.
    roster = [[(j, int(j == 0)) for j in range(12)] for _ in range(3)]
    swapped = deepcopy(roster)
    swapped[0][5], swapped[1][6] = swapped[1][6], swapped[0][5]
    def view(table):
        return (list(map(len, table)), max(sum(v for _, v in row) for row in table),
                [sum(v for row in table for j, v in row if j == role) for role in range(3)],
                Counter(j for row in table for j, _ in row))
    def unique(table):
        return sum(len(dict(row)) == 12 for row in table)
    need(view(roster) == view(swapped) and unique(roster) == 3 and unique(swapped) == 1,
         "synthetic roster witness")
    need(view(roster)[:3] == ([12, 12, 12], 1, [3, 0, 0]), "first screen pattern")
    return {"unchanged_lengths": True, "unchanged_role_counts": True,
            "unchanged_global_frequencies": True, "synthetic_duplicate_rows": 2}


def adverse():
    screen = read("screens/17738.json")
    failures = []
    def reject(name, fn, *args):
        try:
            fn(*args)
        except ValueError:
            failures.append(name)
        else:
            raise AssertionError(name)

    for name, patch in (("missing_ballot_unheld", {"ballots": 35}),
                        ("missing_evidence", {"matched": 2}),
                        ("role_overflow", {"RUG_GUARD": 1}),
                        ("preliminary_without_risk", {"preliminary": 1}),
                        ("unsupported_approval", {"approved": 1}),
                        ("false_freshness", {"fresh_rows": 1}),
                        ("boolean_counter", {"approved": False})):
        altered = deepcopy(screen)
        altered["row_counts"].update(patch)
        reject(name, check, altered)
    receipt, ready = read("First.json"), read("ready.json")
    receipt["vote_counts"] = ready["ballots"] = [11, 12, 13]
    reject("same_total_bad_lengths", reconcile, receipt, ready, screen)
    held = deepcopy(screen)
    held["row_counts"]["ballots"] = 35
    held["counts"]["holds"] = 1
    need(not check(held)["ballot_total_agrees"], "held discrepancy lost")
    zero = {"counts": {"candidates": 0, "complete": 0, "workers": 12, "holds": 0},
            "row_counts": {}, "projected": True}
    need(check(zero)["reported_matches"] == 0, "empty batch")
    return {"rejected": failures, "held_discrepancy": True, "empty_supported": True,
            "followup": followup(), "synthetic": True}


if __name__ == "__main__":
    print(json.dumps({"first": first(), "adverse": adverse()}, indent=2, sort_keys=True))
