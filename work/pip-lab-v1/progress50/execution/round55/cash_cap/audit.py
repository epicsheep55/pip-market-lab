"""PIP-408. Count one frozen anonymous projection without restoring missing fields.

Before reading outcomes, partition by preliminary market qualification,
exact 500000 principal and retained quote flag. Count amount and sale
minimum independently of principal. Examine lot, review, migration and
quote times separately. Expose only aggregates, never per-record details.
"""
from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROWS = HERE.parents[2] / "steps/grouping/Rows.json"
PIN = "feb8caee3973f0c3de8a39298deabbee574b8afd88e72ff12deb47aae0813b97"


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate field")
    return result


def _bad(value):
    raise ValueError("nonfinite input")


def _read():
    if not __debug__ or not (HERE.parent / "Plan.md").is_file():
        raise ValueError("frozen plan and assertions required")
    if ROWS.resolve(strict=True) != ROWS:
        raise ValueError("redirected source")
    raw = ROWS.read_bytes()
    if sha256(raw).hexdigest() != PIN:
        raise ValueError("unexpected projection")
    rows = json.loads(raw, object_pairs_hook=_unique, parse_constant=_bad)
    assert type(rows) is list and rows and all(type(r) is dict for r in rows)
    return rows


_FIELDS = set(("amount asset at back band base ceiling confirmed covered cycle dex exit_skipped "
               "fee i impact_kind inferred macro macro_reason migration migration_at pool principal "
               "quote quote_reason route_also rug same_mint same_pool side source threshold veto").split())
_MARKET = ("confirmed", "covered", "dex", "same_mint", "same_pool", "source")


def _time(v):
    return type(v) in (int, float) and math.isfinite(v) and v > 0


def _match(r):
    return (r["asset"] != r["pool"] and all(r[k] is True for k in _MARKET)
            and _time(r["migration_at"]) and 0 <= r["at"] - r["migration_at"] <= 90)


def _prelim(r):
    return _match(r) and r["migration"] is True and r["rug"] is True


def _counts(rows):
    # Every input row's exact key set has been verified. A missing field
    # cannot be replaced by a principal, an impact band or another timestamp.
    return dict(rows=len(rows), distinct_markets=len({(r["asset"], r["pool"]) for r in rows}),
                matched=sum(map(_match, rows)), preliminary=sum(map(_prelim, rows)),
                principal_500000=sum(r["principal"] == 500000 for r in rows),
                quoted=sum(r["quote"] for r in rows),
                retained_amount=sum(r["amount"] is not None for r in rows),
                retained_back=sum(r["back"] is not None for r in rows),
                retained_raw_lot=sum("tokens_quote_raw" in r for r in rows),
                review_times=sum(_time(r["at"]) for r in rows),
                migration_times=sum(_time(r["migration_at"]) for r in rows),
                buy_quote_times=sum("quote_at" in r for r in rows),
                sale_quote_times=sum("exit_quote_at" in r for r in rows),
                reasons=dict(sorted(Counter(r["quote_reason"] for r in rows).items())))


def check():
    rows = _read()
    assert len(rows) == 60 and all(set(r) == _FIELDS for r in rows)
    assert [r["i"] for r in rows] == list(range(60))
    assert all(a["cycle"] <= b["cycle"] for a, b in zip(rows, rows[1:]))
    for r in rows:
        assert all(type(r[k]) is bool for k in (*_MARKET, "migration", "rug", "quote"))
        assert all(type(r[k]) is int for k in ("principal", "asset", "pool", "cycle"))
        assert _time(r["at"]) and (r["migration_at"] is None or _time(r["migration_at"]))
        assert not r["quote"] and r["amount"] is None and r["back"] is None
    principal = Counter(r["principal"] for r in rows)
    assert principal == {500000: 19, 750000: 37, 820000: 4}
    exact = [r for r in rows if r["principal"] == 500000]
    groups = dict(all=rows, exact50=exact, preliminary=[r for r in rows if _prelim(r)],
                  preliminary50=[r for r in exact if _prelim(r)])
    details = {k: _counts(v) for k, v in groups.items()}
    keys = ("rows", "distinct_markets", "matched", "preliminary", "review_times", "migration_times")
    assert {k: tuple(v[key] for key in keys) for k, v in details.items()} == {
        "all": (60, 21, 49, 8, 60, 49), "exact50": (19, 6, 19, 3, 19, 19),
        "preliminary": (8, 4, 8, 8, 8, 8), "preliminary50": (3, 2, 3, 3, 3, 3),
    }
    assert details["exact50"]["reasons"] == {"impact": 3, "no_sale": 1, "safety": 15}
    assert details["preliminary50"]["reasons"] == {"impact": 3}
    assert details["preliminary"]["reasons"] == {"impact": 8}
    assert details["all"]["reasons"] == {"impact": 8, "no_sale": 4, "safety": 48}
    assert not any(details["all"][key] for key in ("quoted", "retained_amount", "retained_back",
                                                    "retained_raw_lot", "buy_quote_times", "sale_quote_times"))
    return dict(groups=details, principal_counts={str(k): principal[k] for k in sorted(principal)},
                disposition="No retained quote amount or sale minimum. Raw lot and both quote timestamps "
                            "are absent from the schema. Review and migration times cannot replace them.")


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
