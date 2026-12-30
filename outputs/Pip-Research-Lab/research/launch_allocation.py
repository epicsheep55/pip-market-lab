"""Reconcile an anonymized launch sequence. This is not an origin authenticator."""
from dataclasses import dataclass
from fractions import Fraction

from .schema import Market, finite


@dataclass(frozen=True, slots=True)
class Origin:
    market: Market
    created_at: int
    detected_at: int
    finalized: bool
    matched: bool


@dataclass(frozen=True, slots=True)
class Event:
    kind: str
    quantity: int = 0


@dataclass(frozen=True, slots=True)
class Allocation:
    proof: Origin
    issue: int
    curve: int
    direct: int
    other: int

    @property
    def outside_curve(self):
        return Fraction(self.direct + self.other, self.issue)


@dataclass(frozen=True, slots=True)
class Candidate:
    market: Market
    observed_at: int
    adverse: bool | None
    sale_recent: bool | None
    migration_checked: bool | None
    history: str


def _origin(proof):
    return (type(proof) is Origin and type(proof.market) is Market
            and proof.matched is True and proof.finalized is True
            and type(proof.created_at) is int and type(proof.detected_at) is int
            and 0 < proof.created_at <= proof.detected_at <= proof.created_at + 300)


def _balanced(value):
    if type(value) is not Allocation or not _origin(value.proof):
        return False
    parts = (value.issue, value.curve, value.direct, value.other)
    return (all(type(n) is int and 0 <= n < 2**64 for n in parts)
            and value.curve > 0 and value.curve + value.direct + value.other == value.issue)


def measure(events, proof, *, expected_issue, remaining_curve):
    """Require one issuance and revocation before any transfer out of the curve.

    Inputs are normalized categories and aggregate integer units. The caller
    supplies provenance flags. Ambiguous ordering or missing units stay unknown.
    """
    if (not _origin(proof) or type(events) not in (list, tuple) or len(events) < 3
            or type(expected_issue) is not int or not 0 < expected_issue < 2**64
            or type(remaining_curve) is not int or not 0 < remaining_curve <= expected_issue):
        return None
    if any(type(e) is not Event or type(e.quantity) is not int or type(e.kind) is not str
           for e in events):
        return None
    if tuple(events[:3]) != (Event("initialize"), Event("issue", expected_issue), Event("revoke")):
        return None
    moved = {"direct": 0, "other": 0}
    for event in events[3:]:
        if event.kind not in moved or not 0 < event.quantity < expected_issue:
            return None
        moved[event.kind] += event.quantity
    value = Allocation(proof, expected_issue, remaining_curve, **moved)
    return value if _balanced(value) else None


def screen(candidate, value, now, *, cap_bps=100):
    """Return a study label. Missing provenance never becomes a positive result."""
    if (type(candidate) is not Candidate or type(candidate.market) is not Market
            or type(cap_bps) is not int or not 1 <= cap_bps <= 100
            or not finite(now, 1) or type(candidate.observed_at) is not int
            or not 0 < candidate.observed_at <= now <= candidate.observed_at + 120):
        return "UNKNOWN"
    if (candidate.adverse is True or candidate.sale_recent is False
            or candidate.migration_checked is False):
        return "BLOCKED"
    if (candidate.adverse is not False or candidate.sale_recent is not True
            or candidate.migration_checked is not True):
        return "UNKNOWN"
    if candidate.history == "available":
        return "HISTORY_AVAILABLE"
    if (candidate.history != "pending" or not _balanced(value)
            or value.proof.market != candidate.market
            or value.proof.detected_at > candidate.observed_at):
        return "UNKNOWN"
    if not value.direct or value.other or value.outside_curve > Fraction(cap_bps, 10_000):
        return "REVIEW"
    return "SCREEN_CLEAR"
