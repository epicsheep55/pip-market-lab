"""PIP-375. Static public projection only. No scanner, application imports or raw records.

Source trace for the recorded flag, not a recheck of unretained quantities:
steps/window/read.py project() uses steps/sample/first.py:69, which records
watch_lots/match.py quality() == "usable". That check requires both quote legs,
coverage, verified status, matching asset and pool, supported market and program,
no bound USDC conversion, three positive uint64 amounts, identical plan and input
in millionths, 0–1% impact, both ages within 60 seconds and a 0–12 second gap.
The projection folds no_full and later_invalid together. The macro category can
give context but does not identify the first failing quantity or timing condition.
"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


def positive(n):
    return type(n) is int and 0 < n < 2**64


def valid(r):
    if type(r) is not dict or type(r.get("quote")) is not bool:
        return False
    if not positive(r.get("principal")) or r["principal"] > 1_000_000:
        return False
    if not {"amount", "back", "ceiling", "quote_reason"} <= r.keys():
        return False
    if r["quote"]:
        return (r["quote_reason"] == "verified" and positive(r["amount"])
                and r["principal"] == r["amount"] and positive(r["back"])
                and type(r["ceiling"]) is int)
    return all(r[k] is None for k in ("amount", "back", "ceiling"))


def check(rows):
    """Count verified statuses independently of the source's stricter quote-quality flag."""
    assert len(rows) == 179 and all(r["i"] == i for i, r in enumerate(rows))
    assert all(valid(r) for r in rows)
    verified = [r for r in rows if r["quote_reason"] == "verified"]
    unavailable = [r for r in verified if not r["quote"]]
    nonverified = [r for r in rows if r["quote_reason"] != "verified"]
    usable = [r for r in rows if r["quote"]]
    assert (len(verified), len(unavailable), len(nonverified), len(usable)) == (17, 16, 162, 1)
    assert all(r["macro_reason"] == r["inferred"] == "route_impact" for r in unavailable)
    assert all(r["impact_kind"] == "none" for r in unavailable)
    assert all(not {"tokens_quote_raw", "units", "quote_at", "exit_quote_at", "quote_full",
                    "quote_coverage", "impact_pct"} & r.keys() for r in rows)
    q, = usable
    assert (q["i"], q["principal"], q["amount"], q["back"]) == (132, 500000, 500000, 482295)
    assert q["veto"] is True and q["macro"] is False
    sizes = Counter(str(r["principal"]) for r in unavailable)
    assert sizes == {"500000": 7, "750000": 2, "820000": 7}
    # A missing price is admissible in a projected row. Corrupt evidence is not.
    mutations = [dict(q, amount=v) for v in (None, False, 0, 499999, 500001, 500000.0)]
    mutations += [dict(q, back=v) for v in (None, True, 0, -1, 2**64, 482295.0)]
    mutations += [dict(q, quote=1), dict(q, quote_reason="impact"), dict(q, principal=500000.0)]
    mutations += [dict(unavailable[0], **{k: 1}) for k in ("amount", "back", "ceiling")]
    assert all(not valid(r) for r in mutations)
    return dict(rows=len(rows), verified_status=len(verified), verified_without_usable_quote=len(unavailable),
                verified_unusable_principal_micro_usdc=dict(sorted(sizes.items())),
                verified_unusable_macro_route_impact=len(unavailable), other_statuses=len(nonverified),
                missing_price_amount_and_return=sum(r["amount"] is None and r["back"] is None for r in rows),
                usable_exact_amount=len(usable), usable_index=q["i"], entry_micro_usdc=q["amount"],
                minimum_return_micro_usdc=q["back"], retained_raw_token_quantities=0,
                malformed_retained_amount_rows=0, upstream_malformed_count=None, synthetic_mutations_rejected=len(mutations),
                interpretation="The source required usable quote quality. A verified status alone did not suffice.",
                limitation="The projection omits the token lot, both quote times and numeric impact. The original failing field cannot be reconstructed.")


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[3] / "steps/window/Rows.json"
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == "81d49f7f978b99bd64f951aad278a314aad99205b63a84b20fdb329cc15f91e5"
    print(json.dumps(check(json.loads(raw)), sort_keys=True))
