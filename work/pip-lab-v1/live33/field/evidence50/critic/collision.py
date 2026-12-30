"""PIP-460. Counterexample for the compact first receipt only. No collector imports."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path


LAB = Path(__file__).resolve().parents[4]
SOURCES = {
    "live33/operator/First.json": "ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517",
    "live33/operator/Protocol.md": "61eb388cdeaec367de75960377f157871f7130e99923db1ffab619eb96a9a6eb",
    "live33/operator/observe.py": "acdcd85f273ebdaa0564c100736c4eb4d831011ae4a65ab0c88d89d45b9ce14d",
}


def first():
    for name, expected in SOURCES.items():
        data = (LAB / name).read_bytes()
        if sha256(data).hexdigest() != expected:
            raise ValueError("Changed receipt or protocol")
        if name.endswith("First.json"):
            receipt = json.loads(data)
    return receipt


def compact(header, rows):
    # Publication context is fixed. Only recompute the fields attributable
    # to the invented rows. No response, direction, venue or call is inferred.
    n = len(rows)
    reports = sum(r["report"] for r in rows)
    requested = sum(r["reader"] for r in rows)
    complete = sum(r["pair"] for r in rows)
    counts = dict(candidates=n, reports=reports, omissions=n-reports,
                  requested=requested, complete=complete, fresh_until_ms=0,
                  workers=12, holds=0, risk_outage=False, now_ms=header["counts"]["now_ms"])
    return dict(at=header["at"], published=header["published"], cycle=header["cycle"],
                counts=counts, skipped=n-requested, failed=requested-complete,
                vetoed=sum(r["veto"] for r in rows), approved=sum(r["approved"] for r in rows),
                vote_counts=[r["ballots"] for r in rows])


def proof():
    receipt = first()
    # An independent reviewer may or may not have preserved the migration
    # clock in a separate copy. No retaining party is assigned an approval.
    base = [dict(order=i, ballots=12, report=True, veto=True, approved=False,
                 reader=False, pair=False, independent_migration_clock=None)
            for i in range(3)]
    retained = deepcopy(base)
    retained[0]["independent_migration_clock"] = dict(age_at_scan_s=10, age_at_review_s=11)
    for rows in (base, retained):
        if compact(receipt, rows) != receipt:
            raise AssertionError("A fictional case contradicts the first receipt")
        if any(not row["veto"] or row["approved"] or row["reader"] or row["pair"] for row in rows):
            raise AssertionError("Invented progress or quote evidence")
    if base[0]["independent_migration_clock"] is not None or retained[0]["independent_migration_clock"] is None:
        raise AssertionError("Missing independent distinction")
    return dict(checks=2, same_first_projection=True, fictional_originals=2,
                independent_clock_present_for_first_row=[False, True],
                requested=0, completed_pairs=0, vetoed=3, approved=0,
                decision="Keep the first result as no checks. Every row was vetoed.",
                disproof="Identical complete summaries permit both a retained independent migration timestamp and no such record. Neither removes the veto. Zero failed checks cannot demonstrate successful pricing or a provider failure.",
                next_test="Require the original in order, independently matched market and migration clocks, named votes and no veto before considering a later record.",
                official_credit=0, verified_trades=0, live_authority=False)
