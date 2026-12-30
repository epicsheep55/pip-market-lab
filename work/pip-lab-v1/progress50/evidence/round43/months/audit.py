"""PIP-379. How much does a first-visit display hide? Anonymous row ordinals only."""
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SOURCES = {
    "steps/window/Plan.md": "e0cd485d42c75b655bf72c30e2006ebbd6f2eded549a37590df4d537a835cd76",
    "steps/window/Rows.json": "81d49f7f978b99bd64f951aad278a314aad99205b63a84b20fdb329cc15f91e5",
}


def _read():
    for name, expected in SOURCES.items():
        path = ROOT / name
        if not path.is_file() or path.resolve() != path:
            raise ValueError("Missing or redirected source")
        data = path.read_bytes()
        if sha256(data).hexdigest() != expected:
            raise ValueError("Sealed source differs")
        if name.endswith(".json"):
            rows = json.loads(data)
    return rows


def _preliminary(row):
    flags = ("dex", "confirmed", "same_mint", "same_pool", "source", "covered", "migration", "rug")
    return (all(row[key] is True for key in flags)
            and row["asset"] != row["pool"] and row["migration_at"] is not None
            and 0 <= row["at"] - row["migration_at"] <= 90)


def _market(row):
    return row["asset"], row["pool"]


def _key(row):
    # A missing indication has no quote amount. Group on the planned amount.
    return _market(row), row["principal"]


def _first(rows, key=_key):
    seen = {}
    for row in rows:
        seen.setdefault(key(row), row)
    return list(seen.values())


def _view(rows):
    return dict(count=len(rows), at_50=sum(r["principal"] == 500000 for r in rows),
                retained_i=[r["i"] for r in rows], usable_i=[r["i"] for r in rows if r["quote"]])


def _audit(rows):
    if any(r["i"] != n or type(r["i"]) is not int or type(r["quote"]) is not bool
           or type(r["principal"]) is not int or r["principal"] <= 0 for n, r in enumerate(rows)):
        raise ValueError("Invalid row or scanner order")
    if any(a["cycle"] > b["cycle"] or a["at"] > b["at"] for a, b in zip(rows, rows[1:])):
        raise ValueError("Chronology reversal")
    useful = [r for r in rows if r["quote"]]
    if len(useful) != 1:
        raise ValueError("Expected one usable indication")
    target, = useful
    if not _preliminary(target) or target["amount"] != target["principal"] or target["back"] is None:
        raise ValueError("Unexpected indication or amount")
    screened = [r for r in rows if _preliminary(r)]
    first = _first(rows)
    before = [r for r in first if _preliminary(r)]
    after = _first(screened)
    added = [r for r in after if r not in before]
    visits = [r for r in rows if _market(r) == _market(target)]
    def visit(r):
        return dict(i=r["i"], principal=r["principal"], preliminary=_preliminary(r), usable=r["quote"])
    return dict(
        observations=len(rows), cycles=len({r["cycle"] for r in rows}),
        markets=len(_first(rows, _market)), all_at_50=sum(r["principal"] == 500000 for r in rows),
        first_market_size=_view(first), first_then_screen=_view(before),
        screen_then_first=_view(after), all_screened=_view(screened),
        added_by_screening_first=[dict(original_i=next(f["i"] for f in first if _key(f) == _key(r)),
                                       retained_i=r["i"], principal=r["principal"]) for r in added],
        usable_i=target["i"], target_market_visits=[visit(r) for r in visits],
        preceding_reviews=target["i"], preceding_screened=screened.index(target),
        earlier_same_size_i=[r["i"] for r in visits if r["i"] < target["i"] and _key(r) == _key(target)],
        later_same_size_i=[r["i"] for r in visits if r["i"] > target["i"] and _key(r) == _key(target)],
        market_only_keeps_usable=target in _first(rows, _market),
        screened_market_only_keeps_usable=target in _first(screened, _market),
        note="Zero-based source indices. Amounts are planned millionths. Preliminary checks cover the "
             "market, Migration and Rug Guard. Each view uses the same visits. A reference indication "
             "does not establish approval or a completed sale.")


def proof():
    return _audit(_read())
