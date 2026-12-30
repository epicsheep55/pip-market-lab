"""PIP-345. Verify only the recorded provenance and risk votes of the sealed watch sample."""
import json
from hashlib import sha256
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
_ROWS = "steps/impact/Rows.json"
_AGREEMENT = "steps/impact/Agreement.json"
_COUNTS = "steps/impact/Counts.json"
SOURCES = {
    _ROWS: "815a4b5e9fa0ed60862216cc965f99b38c9c84da858949e1c50ac8e323f8a4c1",
    _AGREEMENT: "7f067fb59a167b991bc194d96a626c0fe8c5101cb93aaa656df0748bad9e8399",
    _COUNTS: "9bd4e7f13c99463a5635e816cd583239a4167ed8f09abc396f4a0c859c79357a",
}


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _read(name):
    raw = (_ROOT / name).read_bytes()
    _require(sha256(raw).hexdigest() == SOURCES[name], "Changed retained record")
    return json.loads(raw)


def _count(value, expected):
    _require(type(value) is int and value == expected, "Missing or conflicting count")


def _inspect(rows, agreement, counts):
    """Use the agreed preliminary counts. Do not redo the market screen."""
    _require(agreement.get("observation") == counts.get("rows") == SOURCES[_ROWS]
             and agreement.get("counts") == SOURCES[_COUNTS], "Unmatched source documents")
    _require(counts.get("public_only") is True and counts.get("permission") is False
             and agreement.get("execution_permitted") is False, "Unconfirmed reference safeguards")
    _count(counts.get("disarmed_checks"), 2)
    _count(counts.get("forward_trades"), 0)
    _count(agreement.get("verified_new_trades"), 0)
    _require(type(rows) is list and rows, "Missing reference observations")
    for row in rows:
        _require(type(row) is dict and type(row.get("principal")) is int
                 and all(type(row.get(key)) is bool for key in ("migration", "rug", "macro", "veto")),
                 "Missing or mistyped reference fields")
        _require(row["macro"] is False and row["veto"] is True, "Changed risk vote or veto")

    target = [r for r in rows if r["principal"] == 500000]
    participation = sum(r["migration"] and r["rug"] for r in target)
    for name, expected in (("all", len(rows)), ("guard50", participation)):
        _count(agreement.get("cohorts", {}).get(name, {}).get("rows"), expected)
        _count(counts.get(name, {}).get("reviews"), expected)
    _count(counts.get("all", {}).get("size", {}).get("500000"), len(target))
    _count(counts.get("guard50", {}).get("size", {}).get("500000"), participation)
    return dict(watch_only=True, observations=len(rows), proposed_50c=len(target),
                preliminary_50c=participation, rug_yes_50c=sum(r["rug"] for r in target),
                macro_yes=sum(r["macro"] for r in rows),
                both_risk_yes_50c=sum(r["rug"] and r["macro"] for r in target),
                vetoes_50c=sum(r["veto"] for r in target),
                missing_approval="Macro", verified_new_trades=0, execution_permitted=False)


def proof() -> dict:
    return _inspect(_read(_ROWS), _read(_AGREEMENT), _read(_COUNTS))
