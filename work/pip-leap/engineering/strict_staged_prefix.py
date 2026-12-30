"""Supplementary gate for cumulative staged manifests.

The caller authenticates the expected issuer, release order and digest outside
this program. This module checks the manifest bytes, exact declared types and
the already accepted prefix. It has no file, wallet or network interface.
It leaves the staged reader and the frozen arithmetic verifier unchanged.
"""
from dataclasses import asdict, fields
from staged_depth_coverage import (
    Journal, Pin, Rejected, canonical, decode, demand, digest, uint
)


def checked_append(journal, head, pinned_digest, raw_manifest, members):
    """Accept a cumulative JSON list of complete Pin objects and raw delta pairs."""
    demand(type(journal) is Journal and type(head) is str and head == journal.head,
           "untrusted current head")
    demand(type(raw_manifest) is bytes and 0 < len(raw_manifest) <= 65536,
           "manifest framing")
    demand(type(pinned_digest) is str and digest(raw_manifest) == pinned_digest,
           "manifest digest")
    rows = decode(raw_manifest)
    demand(type(rows) is list and len(journal.records) < len(rows) <= 18,
           "not an extending manifest")
    required = {f.name for f in fields(Pin)}
    pins = []
    for j, row in enumerate(rows):
        demand(type(row) is dict and set(row) == required, "complete pin fields")
        for key in ("slot", "disposition", "receipt_id", "sha256"):
            demand(type(row[key]) is str, "untyped string")
        demand(uint(row["length"], 65536), "untyped length")
        for key in ("first_seen_ms", "published_ms"):
            demand(row[key] is None or uint(row[key]), "untyped moment")
        if j < len(journal.records):
            old = asdict(journal.records[j].pin)
            demand(canonical(row) == canonical(old), "typed prefix mismatch")
        pins.append(Pin(**row))
    return journal.append(head, pins, members)


def self_test():
    # This first observation is a synthetic missed appointment. Its zero
    # length is intentional and exposes False == 0 and 0.0 == 0 aliases.
    first = Pin("1a", "MISSED", "closed-a", 0, "", 1, None)
    second = Pin("1b", "FAILED", "closed-b", 0, "", 2, 3)
    j = Journal()
    raw_first = canonical([asdict(first)])
    j = checked_append(j, j.head, digest(raw_first), raw_first, [])
    original = j.head
    good = [asdict(first), asdict(second)]
    raw = canonical(good)
    extended = checked_append(j, original, digest(raw), raw, [])
    if len(extended.records) != 2 or extended.records[0] != j.records[0]:
        raise AssertionError("accepted continuation")
    count = 1

    def reject(b, pin=None, head=None):
        nonlocal count
        try:
            checked_append(j, original if head is None else head,
                           digest(b) if pin is None else pin, b, [])
        except Rejected:
            if j.head != original or len(j.records) != 1:
                raise AssertionError("changed historical row")
            count += 1
            return
        raise AssertionError("accepted invalid fixture")

    for key, value in (
        ("length", False), ("length", 0.0), ("length", "0"),
        ("first_seen_ms", True), ("first_seen_ms", 1.0),
        ("published_ms", 0), ("receipt_id", "substitution"),
    ):
        reject(canonical([{**good[0], key: value}, good[1]]))
    altered = dict(good[0])
    del altered["published_ms"]
    reject(canonical([altered, good[1]]))
    reject(canonical([good[0], {**good[1], "length": False}]))
    reject(raw.replace(b'"length":0', b'"length":0,"length":0', 1))
    reject(raw + b"\n", digest(raw))
    reject(raw, head=Journal().head)
    reject(raw_first)
    return {"mode": "synthetic", "checks": count}


if __name__ == "__main__":
    print(self_test())
