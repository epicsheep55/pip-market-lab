"""Read published plans and aggregate receipts only. Never replay a decision or a sale."""
from datetime import date
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SOURCES = {
    "Plan.md": "9ed9945f20a7fcc67ca2897007cb50d34526c136e218241f082e334fc9d4d082",
    "Freeze.json": "31a48aefb172039aa6f77c2d473c9c885425346024171987ef25bfe3192399d2",
    "Nominated.json": "76892f4d642fb866817a256cc2cdbb4511dd393448bf107dd4ba3d2a7616e0fe",
    "Agreement.json": "3181271b92f44e4d6397708c9d88c4ef3ac3e1e2587c0c00ad4bf245f183fd70",
    "evidence/calculator/AccountsChecks.json": "d1bfc8e89593251c5e2e4b3312a761dc5cac6cca1055f0712306865c830c7941",
    "evidence/calculator/Audit.json": "b46c89e349a48199baf10a5185cca4453e79eecfaedcdfea7f305cc730ceb610",
    "evidence/calculator/OriginalChecks-v1-failed.json": "a78a839130d7c795df575c40f94f94f67c843b48d6a6e274e1a6e298b107f7a2",
    "evidence/calculator/OriginalChecks.json": "06e4bd30c5a863346616131b4784584c15a35a683b1b806c1c78f0a48c92bb03",
    "preflight/Catalogue.json": "fc185c60638e75ef52a7700c08e45466bf693bd633a2f9bd6affca672cb0710c",
    "preflight/Catalog.md": "0e74f4203939c9691ac1da6e01d73d40d7f0f89f7741ce249e1e741de39052a6",
    "costs/round11/Review.md": "26b602a1b041f27da4e5c2ec2ef0475a2784f617a3958b8215c3f97f9afad8be",
}


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _read(name):
    path = ROOT / name
    _require(path.resolve() == path, "Unexpected source location")
    data = path.read_bytes()
    _require(sha256(data).hexdigest() == SOURCES[name], "Review changed source " + name)
    return json.loads(data) if name.endswith(".json") else data.decode("utf-8")


def _retry(failed, fixed):
    changes = {k for k in failed if failed[k] != fixed.get(k)}
    _require(failed.keys() == fixed.keys() and changes == {"calculator_sha256", "months_sha256"},
             "Unmatched original inputs or accounts")
    _require(fixed["accounts"] == 8 and fixed["rules"] == 1, "Unexpected original count")
    return dict(count_if_added=failed["accounts"] + fixed["accounts"],
                distinct_accounts=fixed["accounts"], additional_observation_dates=0,
                changed="Calculator and monthly report changed. Account and nomination hashes match.")


def proof():
    plan, seal, nominations = map(_read, ("Plan.md", "Freeze.json", "Nominated.json"))
    agreement = _read("Agreement.json")
    checks, audit, failed, fixed = (_read("evidence/calculator/" + file + ".json") for file in
                                   ("AccountsChecks", "Audit", "OriginalChecks-v1-failed", "OriginalChecks"))
    catalog = _read("preflight/Catalogue.json")
    terms, review = _read("preflight/Catalog.md"), _read("costs/round11/Review.md")
    _require(seal["sources"]["progress50/Plan.md"] == SOURCES["Plan.md"]
             and nominations["seal"] == SOURCES["Freeze.json"], "Detached plan")
    _require("1 August 2025 to 27 December 2026 inclusive" in plan
             and "1 August 2026 through the end" in plan and "Do not call the suffix fresh" in plan
             and "one row every six hours" in terms, "Different calendar")
    full, restart, end = date(2025, 8, 1), date(2026, 8, 1), date(2026, 12, 27)
    days, suffix = (end-full).days+1, (end-restart).days+1
    _require(full < restart <= end and days*4 == nominations["times"] == checks["nominations_per_rule"],
             "Different decision clock")
    fees = sorted(map(int, agreement["alternatives"]))
    _require(fees == [0, 200, 310, 3100] and "$0, $0.0002, $0.00031 and $0.0031" in plan,
             "Different charge set")
    n = nominations["schedules"]
    _require(set(nominations["nonempty"]) == set(seal["rules"]) | {"original"}
             and n == len(seal["rules"])+1 == agreement["new_rules"]+1 == checks["rules"] == 25
             and n * nominations["times"] == nominations["evaluations"], "Schedule mismatch")
    _require(nominations["source"] == agreement["sha"]["Nominations.csv"] == checks["nominations_sha256"]
             and audit["accounts_sha256"] == checks["accounts_sha256"]
             == agreement["sha"]["evidence/calculator/Accounts.csv"], "Detached account review")
    accounts = n * len(fees) * 2
    _require(accounts == agreement["rows"] == checks["accounts"] == audit["verified_accounts"]
             and agreement["fields"] == accounts * agreement["per_account"], "Account count mismatch")
    _require(fixed["nominations_sha256"] == seal["sources"]["teams/quantity_hold/Signals.csv"]
             and fixed["calculator_sha256"] == checks["calculator_sha256"], "Detached retry")
    _require(catalog["sources"]["Accounts.csv"] == agreement["sha"]["Accounts.csv"]
             and "All 98 schedule identities and 244 account references matched" in review
             and "Only the two verified costs linked to results" in terms, "Detached catalog")
    actions = catalog["test"]["actions"]
    reuse = sorted(int(k) for k,v in actions.items() if v == "compare frozen terms before reusing the recorded result")
    choices = sorted(int(k) for k,v in actions.items() if v == "reuse scheduled picks only, no account found at this charge")
    _require(reuse == fees[:2] and choices == fees[2:] and catalog["test"]["changed_match"] is False,
             "Identical decisions do not guarantee identical execution terms")
    return dict(scope="Published retrospective account counts, the original calculator retry and one catalog lookup.",
                schedules=n, fee_micro_usd_per_side=fees, overlapping_starts=2, accounts=accounts,
                calendar=dict(first=full.isoformat(), restart=restart.isoformat(), last=end.isoformat(),
                              distinct_dates=days, restart_dates=suffix, restart_added_dates=0, fee_added_dates=0,
                              decision_instants=nominations["times"]),
                unseen_replications_from_these_accounts=0, retry=_retry(failed, fixed),
                catalog_example=dict(name=catalog["test"]["match"], compare_terms_before_reuse=reuse,
                                     picks_only=choices, new_observation_dates=0))
