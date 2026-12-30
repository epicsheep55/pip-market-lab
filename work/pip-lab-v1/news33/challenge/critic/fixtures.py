"""Synthetic document witnesses only. No information from the real event census."""
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone


@dataclass(frozen=True)
class Disclosure:
    original: str
    action: str
    date_native: date
    first_seen: datetime
    explicit_utc: datetime | None
    native_offset_minutes: int | None
    evidence: tuple
    related: date | None = None
    approved_prior: str | None = None


def decision(witness, claim, cutoff, allowed_prior=None):
    # A source's title, URL or most recent repost timestamp is not original publication proof.
    if witness.original != claim.original:
        return "different_document"
    if witness.date_native != claim.date_native or witness.explicit_utc != claim.explicit_utc:
        return "replaced_clock"
    if claim.first_seen != witness.first_seen or witness.first_seen > cutoff:
        return "unknown_at_cutoff"
    if witness.explicit_utc is not None:
        if witness.explicit_utc > witness.first_seen:
            return "publication_after_read"
        if witness.native_offset_minutes is None:
            return "zone_unproved"
        zone = timezone(timedelta(minutes=witness.native_offset_minutes))
        if witness.explicit_utc.astimezone(zone).date() != witness.date_native:
            return "native_conflict"
    if claim.approved_prior is not None and (
        claim.approved_prior != witness.approved_prior or allowed_prior is None
        or allowed_prior.original != claim.approved_prior or allowed_prior.original == claim.original
        or allowed_prior.date_native >= claim.date_native or allowed_prior.first_seen > cutoff
    ):
        return "unproved_correction"
    if claim.action != witness.action or claim.related != witness.related:
        return "status_overclaim"
    if claim.action.startswith("macro") and claim.evidence:
        return "macro_attachment"
    if set(claim.evidence) - set(witness.evidence):
        return "unsupported_listing"
    if claim.action in {"halt", "quote_resume", "trade_resume", "actual_trade"} and len(claim.evidence) != 1:
        return "venue_ambiguous"
    age = (cutoff.date() - claim.date_native).days
    if age > 90:
        return "historic"
    if age == 90:
        return "scope_boundary"
    return "document_only" if claim.explicit_utc is None else "timestamp_supported"


def verify():
    us = ("US", "TEST", "ABC", "issuer:test")
    peer = ("IL", "TEST2", "ABC", "local:test")
    other_class = ("US", "TEST", "ABC.B", "issuer:test")
    now = datetime(2026, 12, 30, 16, tzinfo=timezone.utc)
    base = Disclosure("one", "issuer_statement", date(2026, 12, 29), now, None, None, (us,))
    counts = {}

    def test(category, expected, source=base, *, cutoff=now, prior=None, **fields):
        result = decision(source, replace(source, **fields), cutoff, prior)
        if result != expected:
            raise AssertionError((category, result, expected))
        counts[category] = counts.get(category, 0) + 1

    old = replace(base, date_native=date(2026, 8, 12), original="old")
    test("syndication", "historic", old)
    test("syndication", "replaced_clock", old, date_native=now.date())
    test("syndication", "different_document", old, original="syndicated-copy")
    test("syndication", "unproved_correction", old, approved_prior="other")
    corrected = replace(base, approved_prior="old")
    test("syndication", "document_only", corrected, prior=old)
    test("syndication", "unproved_correction", corrected, prior=base)
    test("syndication", "unproved_correction", corrected, prior=replace(old, first_seen=now+timedelta(seconds=1)))
    schedule = replace(base, action="macro_schedule", evidence=(), related=date(2027, 1, 5))
    test("schedule", "document_only", schedule)
    test("schedule", "status_overclaim", schedule, action="macro_result")
    test("schedule", "status_overclaim", schedule, related=base.date_native)
    test("schedule", "macro_attachment", schedule, evidence=(us,))
    test("schedule", "status_overclaim", replace(schedule, related=date(2026, 12, 29)), action="macro_result")
    halted = replace(base, action="halt")
    test("halt", "document_only", halted)
    test("halt", "status_overclaim", halted, action="trade_resume")
    test("halt", "unsupported_listing", halted, evidence=(peer,))
    test("halt", "status_overclaim", replace(halted, action="quote_resume"), action="trade_resume")
    test("halt", "status_overclaim", replace(halted, action="trade_resume"), action="actual_trade")
    test("halt", "venue_ambiguous", halted, evidence=())
    test("halt", "status_overclaim", replace(halted, action="scheduled_reopening"), action="trade_resume")
    test("listing", "unsupported_listing", evidence=(us, peer))
    test("listing", "unsupported_listing", evidence=(other_class,))
    test("listing", "unsupported_listing", evidence=(("IL", "TEST2", "ABC", "issuer:test"),))
    test("listing", "document_only", replace(base, evidence=(us, peer)))
    test("clock", "unknown_at_cutoff", cutoff=now - timedelta(seconds=1))
    test("clock", "unknown_at_cutoff", first_seen=now - timedelta(seconds=1))
    test("clock", "replaced_clock", explicit_utc=now.replace(hour=0))
    test("clock", "scope_boundary", replace(base, date_native=date(2026, 10, 1)))
    test("clock", "document_only", replace(base, date_native=date(2026, 10, 2)))
    test("clock", "publication_after_read", replace(base, explicit_utc=now+timedelta(seconds=1)))
    boundary = replace(base, date_native=now.date(), native_offset_minutes=120,
                       explicit_utc=datetime(2026, 12, 29, 22, tzinfo=timezone.utc))
    test("clock", "timestamp_supported", boundary)
    test("clock", "native_conflict", replace(boundary, native_offset_minutes=0))
    test("clock", "zone_unproved", replace(boundary, native_offset_minutes=None))
    return {"synthetic_only": True, "cases": sum(counts.values()), "by_control": counts}


if __name__ == "__main__":
    import json
    print(json.dumps(verify(), sort_keys=True))
