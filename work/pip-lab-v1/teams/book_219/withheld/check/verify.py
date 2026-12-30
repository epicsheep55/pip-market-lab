"""PIP-219. Read static bytes only. Never load study modules or make requests."""
from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
study = here.parent.parent
pin = "439762022bfd534b76b694f804962cde248679acdbb333a04a9f0ad61735df1f"
receipt = here / "Receipt.json"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def check(condition):
    if not condition:
        raise ValueError("Withdrawal evidence differs. Preserve the original and review offline.")


check(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
      and sys.dont_write_bytecode and sys.argv[1:] in ([], ["--record"]))
freeze = study / "Freeze.json"
check(digest(freeze) == pin)
lock = json.loads(freeze.read_bytes())
check(lock["study"] == "PIP-219" and len(lock["files"]) == 20)
for name, expected in lock["files"].items():
    check(digest(study / name) == expected)
observed = {p.name for p in study.iterdir() if p.name not in {"Freeze.json", "withheld", "review"}}
observed.update("review/" + p.name for p in (study / "review").iterdir())
check(observed == set(lock["files"]))
pre = json.loads((study / "Preflight.json").read_bytes())
check(pre["type"] == "local synthetic tests only" and pre["public_market_requests"] == 0)
check(pre["orders"] == lock["confirmed_orders"] == lock["previous_market_requests_in_study"] == 0)
check(lock["windows"] == ["0030", "0430", "0830", "1230", "1630", "2030"])
check(len(set(lock["roster"])) == 7 and lock["date"] == "2026-12-29" and lock["timezone"] == "UTC")
first = datetime(2026, 12, 29, 0, 30, tzinfo=UTC)
withdrawn = datetime(2026, 12, 28, 23, 31, tzinfo=UTC)
slots, assets = len(lock["windows"]), len(lock["roster"])
comparison = {"immediate_withheld": slots * assets, "four_hour_withheld": (slots - 1) * assets}
check(comparison["immediate_withheld"] == lock["maximum_public_get_attempts"] == 42)
issued = "--record" in sys.argv
prior = None if issued else json.loads(receipt.read_bytes())
when = datetime.now(UTC) if issued else datetime.fromisoformat(prior["checked_utc"])
check(datetime.fromisoformat(lock["utc"]) < withdrawn <= when < first)
result = {
    "study": "PIP-219", "checked_utc": when.isoformat(), "python": sys.version.split()[0],
    "operator_withdrawal_utc_minute": withdrawn.isoformat(timespec="minutes"),
    "decision": "Collection withdrawn before the first window. Archive permission was unconfirmed.",
    "basis": "Operator notice, frozen preflight, first permitted start and absence of any capture files.",
    "scope": "Local evidence only. Synthetic examples supply no market prices or trading conclusions.",
    "freeze_sha256": pin, "matching_frozen_files": len(observed), "changed_frozen_files": 0,
    "first_planned_utc": first.isoformat(), "windows_planned": slots, "assets": assets,
    "starts": 0, "study_requests": 0, "provider_denial_record": False, "price_observations": 0,
    "orders": 0, "withheld_by_budget_usdt": {"3100": comparison, "0.62": comparison},
    "total_withheld_rows": 2 * sum(comparison.values()), "verification_sha256": digest(Path(__file__)),
}
if issued:
    with receipt.open("x", encoding="utf-8", newline="\n") as out:
        out.write(json.dumps(result, sort_keys=True, indent=2) + "\n")
check(json.loads(receipt.read_bytes()) == result and digest(freeze) == pin)
print("Verified", len(observed), "frozen files and 154 withheld rows.", digest(receipt))
