"""Fictional counterexamples to inferring a matched approval from batch counts."""
from pathlib import Path
from runpy import run_path
from typing import NamedTuple


class Row(NamedTuple):
    scan: int
    asset: str
    pool: str
    amount: int
    approved: bool
    veto: bool
    expiry: int


def project(rows, now):
    # Every invented row has a report and reached the reader. A row veto
    # and a missing report are different observations.
    return dict(candidates=len(rows), reports=len(rows), omissions=0, requested=len(rows),
                complete=sum(bool(r.expiry) for r in rows), now_ms=now,
                fresh_until_ms=max(r.expiry for r in rows), workers=12, holds=0,
                risk_outage=False)


def proof():
    assess = run_path(str(Path(__file__).resolve().parents[2] / "evidence_gate" / "gate.py"))["assess"]
    now = 100000
    a = Row(0, "A", "pool-A", 500000, True, False, 120000)
    b = Row(1, "B", "pool-B", 500000, False, True, 0)
    cases = {
        "aligned": ([a, b], [0]),
        "other_size": ([a._replace(amount=750000), b], []),
        "different_rows": ([a._replace(expiry=0), b._replace(expiry=a.expiry)], []),
        "veto": ([a._replace(approved=False, veto=True), b], []),
        "first_failed_later_clean": ([a._replace(approved=False, veto=True, expiry=0),
                                      b._replace(approved=True, veto=False, expiry=a.expiry)], [1]),
    }
    common = project([a, b], now)
    observed = {}
    for label, (rows, expected) in cases.items():
        counts = project(rows, now)
        if counts != common:
            raise AssertionError("The comparison must expose exactly the same aggregate")
        result = assess(counts)
        if (result["technical_pass"] is not True or result["market_approval"] is not None
                or result["profit"] is not None or result["live_authority"] is not False
                or result["credit_added"] != 0 or result["verified_trades"] != 0):
            raise AssertionError(label)
        # Necessary intersection only. Even a match cannot establish independent
        # receipts, eligibility, actual funding, a sale or a profit expectation.
        matched = [r.scan for r in rows if r.amount == 500000 and r.approved
                   and not r.veto and r.expiry >= now]
        if matched != expected:
            raise AssertionError(label)
        observed[label] = matched
    # Preserve the first chosen publication. A distinct later pass does not
    # resolve either a failed request or an absent receipt in the earlier one.
    first = assess(project([a._replace(expiry=0)], now))
    second = assess(project([a], now+1))
    if (first["state"], first["technical_pass"], second["technical_pass"]) != ("no_pair", False, True):
        raise AssertionError("Changed chronological contrast")
    if any(x["verified_trades"] or x["credit_added"] or x["live_authority"] for x in (first, second)):
        raise AssertionError("New credit on a fictional publication")
    return dict(checks=len(cases)+1, synthetic=True, same_counts=common, necessary_matches=observed,
                separate_publications=[first["state"], second["state"]], verified_trades=0,
                credit_added=0, live_authority=False, market_approval=None, profit=None,
                decision="A technical pass alone cannot establish which row had both approval and a price at the required size.",
                disproof="Five identical passing reports put the necessary overlap on row zero, row one, or neither. A later pass leaves the earlier failure intact.",
                next_test="Preserve original order and link the selected market, amount and both valid leg receipts to the same review. Independently verify eligibility and any later sale.")
