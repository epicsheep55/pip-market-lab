"""PIP-468. Offline, read-only agreement on the frozen cross-feed inputs."""
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path
import sys


TEAM = Path(__file__).resolve().parent
LAB = TEAM.parents[1]
IDEAS = TEAM.parent / "ideas"


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def run(name):
    return run_path(str(TEAM / (name + ".py")))["check"]()


def digest(p):
    require(p.is_file() and 0 < p.stat().st_size < 1_000_000, str(p))
    return sha256(p.read_bytes()).hexdigest()


def build():
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode, "Use Python 3.12 -B -I -S")
    owners = json.loads((TEAM / "Owners.json").read_text("utf-8"))
    require(len(owners) == 3 and {r["id"]: r["file"] for r in owners} ==
            {"dataset":"readiness.py", "coverage":"coverage/check.py", "critic":"critic/repair.py"},
            "unverified contributors")
    for md in ("Review.md", "Handoffs.md", "critic/Critique.md"):
        p = TEAM / md
        for ref in re.findall(r"\]\(([^)]+)\)", p.read_text("utf-8")):
            target = (p.parent / ref).resolve()
            require(target.is_relative_to(LAB) and target.is_file(), ref)

    ready = run("readiness")
    require(ready == json.loads((TEAM / "Ready.json").read_text("utf-8")), "readiness drift")
    demand = json.loads((IDEAS / "Demand.json").read_text("utf-8"))
    require(digest(IDEAS / "Freeze.md") == demand["freeze"], "changed crossing protocol")
    proof = LAB / "progress50/robustness/round61/extension/Receipt.json"
    require(digest(proof) == "0e8378113524acf8e7a701f64c1c6a2496a0e9e7ee5c85d838bc9f4a8e17278d",
            "missing prior extension evidence")
    prior = json.loads(proof.read_text("utf-8"))
    require(set(ready["source_sha256"].values()) == {prior["hours"], prior["files"]["Delta.csv"]},
            "historical exposure pins")

    grid = run("coverage/check")
    roles = run("coverage/roles")
    boundary = run("coverage/boundary")
    original = run("critic/check")
    repaired = run("critic/repair")
    require(not original["original_ready"] and original["conflicts"] == 0 and
            repaired["verified_rows"] == sum(ready["source_rows"].values()), "initial failure lost")
    require(len(roles["missing_after_deletion"]) == 8, "role omissions")
    for key, case in ready["cases"].items():
        signal, execution, window = key.split("|")
        slot = signal + "|" + window
        schedule = grid["cases"][slot]
        census = roles["cases"][slot]
        require(case["keys"] == schedule["hours"] == census["minimum"]["keys"]
                and case["full_olc_fields"] == census["all_three_fields"]
                and schedule["fields"] == census["preferred"]["fields"]
                and case["excluded_late"] == schedule["late"]
                and case["in_horizon"] == schedule["eligible"], key)
        if signal == execution:
            require(case["delta"] == repaired["crossed"][window]["diagonal_missing_before"] == 0,
                    "diagonal gap")
        else:
            first = original["by_nomination_feed"][window][signal]
            require(first["missing"] == case["delta"] and first["distinct"] == case["keys"]
                    and first["in_time"] == case["in_horizon"], "wrong original gap")
    for window, count in (("full",5200), ("restart",1702)):
        require(repaired["crossed"][window]["supplied_by_delta"]
                == ready["union"][window]["delta"] == count
                and repaired["crossed"][window]["missing_after"] == 0, "gap after repair")
    handoff = run("critic/handoff")
    require(handoff["matched_paths"] == 8 and handoff["matched_union"] == 37920
            and len(handoff["rejected"]) == 17, "handoff")
    uses = run("coverage/uses")
    supplemental = run("critic/supplement")
    for feed, direction in (("kucoin","binance_to_kucoin"), ("binance","kucoin_to_binance"),
                            ("both","all")):
        u = uses["feed_qualified_totals"] if feed == "both" else uses["by_execution"][feed]
        s = supplemental["calendars"][direction]
        require(u["cross_new_rows"] == s["appointments"]
                and u["cross_new_keys"] == s["upper_bound_distinct_keys"]
                and u["cross_new_distinct_without_fee"] == s["distinct_prior_closes"]
                and u["outside_crossed"] == u["outside_union"] == s["uncovered_keys"] == 0,
                "unexpected additional demand")
    require(uses["origins"] == {"original":1088, "cross_new":372, "cross_repeated":144}
            and not supplemental["actual_reads_established"], "unverified appointment status")
    files = {f.relative_to(TEAM).as_posix(): digest(f) for f in sorted(TEAM.rglob("*"))
             if f.is_file() and f != TEAM / "Result.json" and "__pycache__" not in f.parts}
    return {"id":"PIP-468", "readiness":"Offline PIP-464 diagnostic only", "proof_sha256":files,
            "demand_sha256":digest(IDEAS / "Demand.json"), "freeze_sha256":demand["freeze"],
            "first_attempt":original, "repair":repaired, "union":ready["union"],
            "field_roles":roles, "boundary":boundary, "handoff":handoff,
            "appointment_windows":uses, "appointment_supplement":supplemental,
            "new_observations":0,"fresh_sales":0,"orders_priced":0,"live_authority":False}


if __name__ == "__main__":
    result = build()
    stored = json.loads((TEAM / "Result.json").read_text("utf-8"))
    require(json.dumps(result, sort_keys=True) == json.dumps(stored, sort_keys=True),
            "PIP-468 receipt or proof drift")
    print("PIP-468 PASS | 8 paths | 37,920 distinct records | 5,200 gaps repaired | "
          "0 missing | 73 of 186 prior closes from supplement | 0 fresh sales")
