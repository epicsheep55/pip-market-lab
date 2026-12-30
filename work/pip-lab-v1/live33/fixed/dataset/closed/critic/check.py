"""Independent closed-screen and anonymous ballot reconciliation. No operator imports.

HTTP status and fixed local refusal codes survive. Response bodies and economic
measurements for refused rows do not. These counts cannot identify a provider
fault, reconstruct a rejected price or show why an individual agent voted NO.
The changed ballot is a structural test only. It does not claim the voter could
legitimately have supported a refused quote.
"""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


FIXED = Path(__file__).resolve().parents[3]
STUDY = FIXED / "operator/study"
NAMES = {"Research.json", "Round1.json", "Round2.json", "Round3.json",
         "Observations.json", "Detail.json"}
VOTERS = frozenset("""WHALE_TRACKER DEV_WATCHER RUG_GUARD X_SENTIMENT VOLUME_ANALYST
 LIQUIDITY_WARDEN TG_SCANNER MIGRATION POSITION_SIZER SNIPER_EXEC EXIT_MANAGER MACRO_CHIEF""".split())


def need(condition):
    if not condition:
        raise ValueError("closed_diagnostic_mismatch")


def pinned(path, expected):
    raw = path.read_bytes()
    need(sha256(raw).hexdigest() == expected)
    return raw


def mutation(reader, files, release, seals, original, detail):
    # A misassigned vote leaves every count reported by the structural reader intact.
    altered = deepcopy(detail)
    record = next(r for r in altered["diagnostics"] if r["reason"] == "assigned")
    votes = record["votes"]
    need(votes["RUG_GUARD"] is True and votes["LIQUIDITY_WARDEN"] is False)
    votes["RUG_GUARD"], votes["LIQUIDITY_WARDEN"] = False, True
    need(sum(votes.values()) == record["yes"])
    wire = (json.dumps(altered, sort_keys=True, ensure_ascii=True, indent=1,
                       allow_nan=False) + "\n").encode("ascii")
    patched = dict(files, **{"Detail.json": wire})
    need(wire != files["Detail.json"])
    plain = reader(patched, release)
    checked = reader(patched, release, seals=seals)
    need(plain["ok"] and plain["counts"] == original["counts"] and
         not checked["ok"] and checked["errors"] == ["external_seals"])
    return dict(changed_votes=2, changed_totals=0, structural_acceptances=1,
                independent_seal_rejections=1)


def check(files):
    seals = json.loads(pinned(STUDY / "Seals.json",
        "c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8"))
    release = json.loads(pinned(STUDY / "Preflight.json",
        "826872afd5d7d7b2af500f7d08e845b324de418d244751e3a686150c0528128e"))["release"]
    need(set(files) == set(seals) == NAMES and all(type(v) is bytes and
         sha256(v).hexdigest() == seals[k] for k, v in files.items()))
    detail = json.loads(files["Detail.json"])
    cycles = json.loads(files["Observations.json"])["cycles"]
    need(len(cycles) == len(detail["screens"]) == 12 and detail["halt"] is None)
    rows, states, seen = [], Counter(), set()
    for i, (cycle, screen) in enumerate(zip(cycles, detail["screens"], strict=True), 1):
        h = screen["health"]
        need(i == cycle["position"] == screen["position"] == h["position"])
        need(h["selected"] == h["ranked"] == len(cycle["rows"]) == 3)
        need(h["slots"] == ",".join(str(row["slot"]) for row in cycle["rows"]))
        need(h["state"] == h["quote_1"] == h["quote_2"] == "partial")
        states[h["state"]] += 1
        for j, row in enumerate(cycle["rows"], 1):
            need(row["slot"] == j and row["selected"] is True and row["started"] is False)
            rows.append(((i, j), row, row["coin"] in seen))
            seen.add(row["coin"])

    def indexed(records):
        refs = {(r["position"], r["slot"]): r for r in records}
        need(len(refs) == len(records) == len(rows) and list(refs) == [key for key, _, _ in rows])
        return refs

    diagnoses, lots = indexed(detail["diagnostics"]), indexed(detail["details"])
    requests = Counter((call["position"], call["slot"], call["kind"]) for call in detail["requests"])
    outcomes, roles, causes, warning, ready, yes_by_case = (Counter() for _ in range(6))
    faults = 0
    for key, row, repeated in rows:
        diag, lot = diagnoses[key], lots[key]
        vote, reason, attempt = diag["votes"], diag["reason"], row["attempt"]
        need(set(vote) == VOTERS and all(type(v) is bool for v in vote.values()))
        need(type(diag["yes"]) is int and diag["yes"] == sum(vote.values()))
        need(type(diag["faults"]) is int and diag["faults"] == 0)
        need(diag["target_8"]*5 == row["amount"]*4)
        faults += diag["faults"]
        yes_by_case[reason] += diag["yes"]
        roles.update(k for k, v in vote.items() if v)
        outcomes[reason] += 1
        warning.update(diag["rug"])
        if diag["chart_ready"]:
            ready[reason] += 1
        need(lot["measures"] is None and not requests[*key, "sale"])
        need((reason == "repeat") == repeated)
        if repeated:
            need(row["preflight"] is None and not diag["flags"] and not diag["rug"])
        elif row["preflight"] is False:
            need(reason == "safety_refused" and diag["rug"] and not diag["flags"]["safety"])
        else:
            need(reason == "assigned" and row["preflight"] is True and
                 diag["macro_observed"] and diag["flags"]["macro"] and not diag["rug"])
        if reason == "assigned":
            need(attempt["event"] == "entry_refused" and requests[*key, "entry"] == lot["dispatches"] == 1)
            need(vote["MIGRATION"] and vote["RUG_GUARD"] and diag["yes"] == 2)
            causes[attempt["reason"]] += 1
        else:
            need(attempt is None and requests[*key, "entry"] == lot["dispatches"] == diag["yes"] == 0)

    need(outcomes == {"repeat": 28, "safety_refused": 3, "assigned": 5} and len(seen) == 8)
    need(roles == {"MIGRATION": 5, "RUG_GUARD": 5} and sum(yes_by_case.values()) == 10)
    need(ready == {"repeat": 13, "assigned": 1})
    need(causes == {"entry_impact": 2, "entry_response": 1, "entry_route_refused": 1,
                    "entry_wrong_pool": 1})
    need(warning == {"contract_refused": 1, "largest_refused": 2, "lp_lock_refused": 2})
    starts = Counter(call["kind"] for call in detail["requests"])
    need(starts == {"entry": 5, "price": 4} and detail["statuses"]["entry_200"] == 5 and
         not detail["problems"] and not detail["guard"])
    # Frozen dataset code only. Never import or execute the operator's collector.
    source = FIXED / "dataset/binding/reader.py"
    pinned(source, "1b50a53c86d5a6917e956d668767f9bb06ef2d6c4f45ac2b1b1f21843a6c0f8a")
    reader = run_path(str(source))["check"]
    bound = reader(files, release, seals=seals)
    need(bound["ok"] and bound["seals_verified"] and not bound["complete"])
    counts = dict(known_cycles=len(cycles), partial_screens=states["partial"], original_rows=len(rows),
                  diagnostics=len(diagnoses), votes=sum(len(d["votes"]) for d in diagnoses.values()),
                  affirmative_votes=sum(roles.values()), faults=faults, missing_diagnostics=0,
                  missing_statuses=0, unknown_rows=0, projected_pairs=0, requests=starts.total())
    need(all(bound["counts"][k] == value for k, value in counts.items()))
    return dict(counts, distinct_coins=len(seen), outcomes=dict(outcomes), votes_by_role=dict(roles),
                chart_ready=dict(ready), safety_codes=dict(warning), entry_refusal_codes=dict(causes),
                price_starts=starts["price"], entry_starts=starts["entry"], sale_starts=starts["sale"],
                entry_http_200=detail["statuses"]["entry_200"], retained_measures=0,
                structural_mutation=mutation(reader, files, release, seals, bound, detail))

