"""Count sealed diagnostic votes on original anonymous review keys. No imports of study code."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
STUDY = HERE.parents[2] / "operator/study"
SCOPE = HERE.parents[1] / "scope"
SEALS = "c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8"
AGREEMENT = "9cb628236ae7d0798768cc2966c652b48b6c7cd2753592e888c79339029555a7"


def need(ok, label):
    if not ok:
        raise ValueError(label)


def unique(items):
    obj = dict(items)
    need(len(obj) == len(items), "duplicate JSON key")
    return obj


def read(path, digest):
    raw = path.read_bytes()
    need(sha256(raw).hexdigest() == digest, path.name)
    return json.loads(raw, object_pairs_hook=unique)


def index(rows):
    out = {}
    for row in rows:
        key = (row["position"], row["slot"])
        need(all(type(n) is int for n in key) and key not in out, "duplicate slot")
        out[key] = row
    return out


def check():
    sealed = read(SCOPE / "Agreement.json", AGREEMENT)
    bound = read(SCOPE / "critic/Votes.json", sealed["files"]["critic/Votes.json"])
    need(sha256((STUDY / "release.py").read_bytes()).hexdigest()
         == sealed["release"] == bound["release_sha256"], "source")
    seals = read(STUDY / "Seals.json", SEALS)
    files = {k: read(STUDY / "one" / k, v) for k, v in seals.items()}
    setup, report, observed = (files[k + ".json"] for k in ("Research", "Detail", "Observations"))
    need(setup["code"] == sealed["release"] and setup["trial"] == bound["manifest_sha256"]
         and report["authorization"] is False and report["halt"] is None, "scope")
    need(all(observed[k] == setup[k] for k in ("start_us", "until_us")), "clock bounds")
    previous = seals["Research.json"]
    cycles, requests = [], []
    for n in range(1, 4):
        name = f"Round{n}.json"
        chunk = files[name]
        need(chunk["previous"] == previous and chunk["halt"] is None, "round chain")
        previous = seals[name]
        cycles.extend(chunk["cycles"])
        requests.extend(chunk["requests"])
    need(previous == report["terminal"] and cycles == observed["cycles"]
         and requests == report["requests"], "concatenated rounds")
    grid = index(dict(r, position=c["position"]) for c in cycles for r in c["rows"])
    diagnostics, details = index(report["diagnostics"]), index(report["details"])
    keys = {(p, s) for p in range(1, 13) for s in (1, 2, 3)}
    need(set(grid) == set(diagnostics) == set(details) == keys and list(grid) == sorted(keys),
         "unaligned reviews")
    sent = index(r for r in requests if r["kind"] == "entry")
    need(set(sent) <= keys and all(x["kind"] in ("price", "entry") for x in requests),
         "unexpected route activity")
    absent, blocked = set(bound["unavailable_inputs"]), set(bound["reference_no"])
    reachable = {"MIGRATION", "RUG_GUARD", "MACRO_CHIEF", "LIQUIDITY_WARDEN"}
    roles = reachable | absent | blocked
    need(len(roles) == 12 and len(absent) == 5 and len(blocked) == 3 and bound["required"] == 10,
         "role mapping")
    yes = {role: set() for role in sorted(roles)}
    first, coins, chart, assigned, refused = set(), set(), set(), set(), set()
    problems = Counter()
    for key, row in grid.items():
        diag, detail = diagnostics[key], details[key]
        coin = row["coin"]
        if coin not in coins:
            first.add(key)
        coins.add(coin)
        need(row["selected"] is True and (key not in first) == (diag["reason"] == "repeat"),
             "first selection by coin")
        need(diag["target_8"] == {500000: 400000, 750000: 600000}[row["amount"]], "label mismatch")
        marks = diag["votes"]
        need(marks.keys() == roles and all(type(v) is bool for v in marks.values())
             and type(diag["chart_ready"]) is bool and type(diag["yes"]) is int
             and diag["yes"] == sum(marks.values()) and diag["faults"] == 0, "ballot")
        for role in roles:
            if marks[role]:
                yes[role].add(key)
        if diag["chart_ready"]:
            chart.add(key)
        if diag["reason"] == "assigned":
            attempt = row["attempt"]
            need(row["preflight"] is True and attempt["event"] == "entry_refused"
                 and attempt["amount"] == row["amount"] and detail["dispatches"] == 1,
                 "unresolved attempt")
            assigned.add(key)
            problems[attempt["reason"]] += 1
        else:
            need(row["attempt"] is None and detail["dispatches"] == 0, "other attempt")
            if key in first:
                need(diag["reason"] == "safety_refused" and row["preflight"] is False, "initial hold")
                refused.add(key)
        need(detail["measures"] is None, "price evidence unexpected")
    need(assigned == set(sent) and assigned | refused == first, "dispatch identities")
    need(not any(yes[k] for k in absent | blocked | {"MACRO_CHIEF", "LIQUIDITY_WARDEN"}),
         "unavailable role passed")
    need(yes["RUG_GUARD"] == yes["MIGRATION"] == assigned, "unexpected pair")
    risk = yes["RUG_GUARD"] & yes["MACRO_CHIEF"]
    both = yes["RUG_GUARD"] & yes["MIGRATION"]

    def summary(group):
        role_totals = {name: len(s & group) for name, s in yes.items()}
        most = max(diagnostics[k]["yes"] for k in group)
        return dict(rows=len(group), coins=len({grid[k]["coin"] for k in group}),
                    pools=len({grid[k]["pool"] for k in group}), votes=12 * len(group),
                    yes=sum(role_totals.values()), affirmative=role_totals,
                    chart=len(group & chart), rug_migration=len(group & both),
                    rug_migration_chart=len(group & both & chart), both_risk=len(group & risk),
                    both_risk_chart=len(group & risk & chart),
                    three_required_chart=len(group & risk & yes["MIGRATION"] & chart),
                    entries_refused=len(assigned & group), max_recorded_yes=most,
                    ceiling_if_only_missing_information_added=most + len(absent))

    original_chart = sorted(first & chart)
    return dict(seals=SEALS, scope=AGREEMENT, all=summary(keys), original=summary(first),
                repeat=summary(keys - first), first_safety_refused=len(refused),
                entry_refusals=dict(sorted(problems.items())),
                chart_original=[dict(position=p, slot=s, input=grid[p,s]["amount"],
                                     size_label_only=diagnostics[p,s]["target_8"],
                                     reason=grid[p,s]["attempt"]["reason"] if (p,s) in assigned
                                     else diagnostics[p,s]["reason"]) for p,s in original_chart],
                mandatory_risk_intersection_upper_bound_with_same_refusals=len(risk),
                all_inputs_reference_ceiling=len(roles) - len(blocked), required=bound["required"])


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True, indent=2))
