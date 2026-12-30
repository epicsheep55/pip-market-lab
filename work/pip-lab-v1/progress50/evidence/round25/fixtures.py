"""Invented losses for offline testing. Never a source of published counts."""
from datetime import datetime, timedelta
from common import digest, example_rule, example_row
from fees import proof


def case(count=1, audit=True):
    rule = example_rule()
    rows, receipts, reviews = [], {}, []
    start = datetime(2026, 1, 1)

    def utc(dt):
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    for n in range(1, count + 1):
        at = start + timedelta(days=2 * (n - 1))
        before = rows[-1]["after"] if rows else 8000000
        row = dict(example_row(), id=f"trial-{n}", signal=utc(at),
                   entry=utc(at + timedelta(hours=1)), exit=utc(at + timedelta(hours=25)),
                   before=before, after_entry=before-500000, after=before-5000,
                   signal_ref=digest(f"signal-{n}"), entry_ref=digest(f"buy-{n}"),
                   exit_ref=digest(f"sell-{n}"))
        receipts.update(proof.examples(row))
        rows.append(row)
        if audit and n in (10, 25, 50, 100):
            reviews.append(dict(mark=n, digest=digest(rows), checked=True))
    return dict(rule=rule, rows=rows, history=[], receipts=receipts,
                as_of=utc(start + timedelta(days=2*count)), reviews=reviews,
                market=[True]*4, candidate_rule=[True]*4, challenges=[False]*4)
