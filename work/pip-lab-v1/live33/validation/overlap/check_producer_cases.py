"""Validate the expected fixtures against the original per-review rule."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
from types import SimpleNamespace


HERE = Path(__file__).resolve().parent
DIGEST = "7e35d729fe25851afaa1df99e503495c87f20a088c728223a3b1da7710743152"


def cases():
    data = (HERE / "ProducerCases.json").read_bytes().replace(b"\r\n", b"\n")
    if sha256(data).hexdigest() != DIGEST:
        raise AssertionError("Original fixture expectations changed")
    return json.loads(data)


def token(row):
    # Timing challenges isolate the two timestamps on an otherwise verified pair.
    quoted = row["quote_at"] is not None
    return SimpleNamespace(
        quote_full=quoted, quote_status="verified" if quoted else row["quote_status"],
        quote_at=row["quote_at"], exit_quote_at=row["exit_quote_at"],
        mint="sample", quote_mint_in_scope="sample", pair="pool", quote_pool="pool",
        entry_quote_raw=500_000, tokens_quote_raw=100, return_quote_raw=499_000,
        impact_pct=0.2, quote_usdc_price=None,
    )


def verify():
    rules = runpy.run_path(str(HERE.parent / "matrix.py"))["reader"]()
    problem = rules["quote_problem"]
    plan = SimpleNamespace(amount=0.50)
    fixtures = cases()
    if len({f["id"] for f in fixtures}) != len(fixtures) or len(fixtures) != 18:
        raise AssertionError("Case coverage")
    counts = {"cases": len(fixtures), "rows": 0, "complete": 0, "expired": 0,
              "failed": 0, "skipped": 0, "vetoed_complete": 0}
    for case in fixtures:
        name, at, rows = case["id"], case["at"], case["rows"]
        expiry = []
        requested = 0
        live = False
        for row in rows:
            counts["rows"] += 1
            candidate = token(row)
            failure = problem(candidate, plan, row["at"])
            if (row["at"] > at or (not failure) is not row["quote_coverage"]
                    or failure and failure != row["quote_status"]):
                raise AssertionError((name, "review", failure))
            requested += int(row["requested"])
            if failure:
                counts["failed" if row["requested"] else "skipped"] += 1
                continue
            if not row["requested"]:
                raise AssertionError((name, "complete without a request"))
            counts["complete"] += 1
            counts["vetoed_complete"] += int(row["risk_veto"])
            expired = bool(problem(candidate, plan, at))
            counts["expired"] += int(expired)
            live |= not expired
            # The frozen rule has already proved that entry precedes or equals exit.
            expiry.append(row["quote_at"] + rules["QUOTE_TTL"])
        expected = dict(cycle=case["cycle"], at=at, skipped=len(rows)-requested,
                        requested=requested, failed=requested-len(expiry), complete=len(expiry),
                        fresh_until=max(expiry, default=0))
        if expected != case["expected"] or live is not case["fresh_at_publication"]:
            raise AssertionError((name, "publication", expected, live))
    return counts


if __name__ == "__main__":
    print(verify())
