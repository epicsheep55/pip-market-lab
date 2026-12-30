"""Fictional disclosure chronology only. The caller supplies an offline reader."""
from copy import deepcopy
from itertools import permutations


ROOT = "https://reports.fixture.example/"
T1 = "2026-12-29T10:00:00Z"
T2 = "2026-12-29T10:00:01Z"
T3 = "2026-12-29T10:00:02Z"
T4 = "2026-12-29T10:00:03Z"
KEYS = ("id", "state", "available_utc", "time_basis", "superseded_by", "superseded_utc")


def event(name, seen, parent=None):
    return dict(id=name, issuer="Fictional Relay Company",
                listings=[dict(country="US", venue="XNAS", symbol="ZZQX",
                               instrument_id="sec:cik:9999999998")],
                category="operations", headline="Fictional milestone",
                fact="The fictional company published an operating update.",
                watch="The next disclosure may clarify the completion date.",
                url=ROOT+name, source="Fictional issuer relations",
                published_date="2026-12-28", published_utc=None, seen_utc=seen,
                related_date=None, supersedes=parent)


def proof(audit):
    passes = 0
    failures = []

    def expect(label, records, cutoff, expected=None):
        nonlocal passes
        try:
            result = audit(deepcopy(records), cutoff)
            if expected is None:
                failures.append([label, "accepted invalid batch"])
                return
            if type(result) is not list or [tuple(item[k] for k in KEYS) for item in result] != expected:
                failures.append([label, "wrong history or order"])
                return
        except ValueError:
            if expected is not None:
                failures.append([label, "rejected valid history"])
                return
        except Exception as exc:
            failures.append([label, type(exc).__name__])
            return
        passes += 1

    # The original was published earlier, read first, then read again AFTER
    # both corrections. Its earlier receipt must determine availability.
    a = event("z-original", T1)
    b = event("b-correction", T2, a["id"]) | dict(
        fact="The fictional company corrected its operating update.",
        published_utc="2026-12-28T22:15:00Z")
    c = event("a-followup", T3, b["id"]) | dict(
        fact="A second correction revised the fictional completion date.")
    later = a | dict(seen_utc=T4)
    first = ("z-original", "current", T1, "date_only", None, None)
    second = ("b-correction", "current", T2, "explicit_utc", None, None)
    old = ("z-original", "superseded", T1, "date_only", "b-correction", T2)
    last = ("a-followup", "current", T3, "date_only", None, None)
    chain = [old, ("b-correction", "superseded", T2, "explicit_utc", "a-followup", T3), last]
    expect("empty batch", [], T1, [])
    expect("first receipt at cutoff", [a], T1, [first])
    expect("second receipt at cutoff", [a, b], T2, [old, second])
    expect("third receipt at cutoff", [a, b, c], T3, chain)
    for n, order in enumerate(permutations([a, b, c, later])):
        expect("input permutation "+str(n), list(order), T4, chain)
    expect("identical receipt", [later, a, a], T4, [first])
    expect("first history remains recoverable", [a], T1, [first])
    expect("same-second edge", [b | dict(seen_utc=T1), a], T1, [
        ("b-correction", "current", T1, "explicit_utc", None, None),
        ("z-original", "superseded", T1, "date_only", "b-correction", T1)])
    expect("distinct document queries", [a | dict(url=ROOT+"view?doc=1"),
           b | dict(url=ROOT+"view?doc=2")], T2, [old, second])
    invalid = {
        "future correction": ([a, b], T1),
        "future reread hidden by earlier duplicate": ([a, later], T1),
        "correction seen before original": ([later, b], T4),
        "earliest correction precedes original": ([b, a | dict(seen_utc=T2), b | dict(seen_utc=T1)], T4),
        "missing target": ([b], T2),
        "self-correction": ([a | dict(supersedes=a["id"])], T1),
        "two-cycle": ([a | dict(supersedes=b["id"]), b | dict(seen_utc=T1)], T1),
        "branch": ([a, b, c | dict(supersedes=a["id"])], T3),
        "different issuer": ([a, b | dict(issuer="Other Fictional Company",
             listings=[dict(b["listings"][0], symbol="ZZQY", instrument_id="sec:cik:9999999999")])], T2),
        "silent fact replacement": ([a, later | dict(fact="The fictional event was cancelled.")], T4),
        "silent date replacement": ([a, later | dict(published_date="2026-12-27")], T4),
        "silent link replacement": ([a, later | dict(url=ROOT+"elsewhere")], T4),
        "silent correction link": ([a, b, b | dict(seen_utc=T3, supersedes=None)], T3),
        "impossible day": ([a | dict(published_date="2026-02-29")], T1),
        "impossible related date": ([a | dict(related_date="2026-04-31")], T1),
        "impossible receipt": ([a | dict(seen_utc="2026-12-28T25:00:00Z")], T1),
        "clock finer than recorded precision": ([a | dict(seen_utc="2026-12-29T10:00:00.1Z")], T2),
        "publication later than receipt": ([a | dict(published_date="2026-12-29", published_utc=T2)], T3),
        "bad cutoff": ([a], "2026-12-31T24:00:00Z"),
    }
    for label, (rows, cutoff) in invalid.items():
        expect(label, rows, cutoff)
    for i, alias in enumerate((a["url"], a["url"]+"#section", a["url"]+"?utm_source=test",
                              ROOT+"extra/../z-original", ROOT+"%7A-original",
                              "https://REPORTS.FIXTURE.EXAMPLE:443/z-original")):
        expect("conflicting URL alias "+str(i), [a, b | dict(url=alias)], T2)
    return dict(synthetic=True, checks=passes+len(failures), passed=passes, failures=failures,
                first_failure=next(iter(failures), None),
                disproof="An earlier publication date and a late reread establish neither early access nor a new disclosure. A correction changes history only at its first verified receipt.",
                next_test="Compare independent receipt evidence and issuer identity before relying on any observed item.")
