"""Read the sealed anonymous projection, never the decisions behind it."""
from datetime import datetime, UTC
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path


SOURCES = {
    "steps/window/Rows.json": "81d49f7f978b99bd64f951aad278a314aad99205b63a84b20fdb329cc15f91e5",
    "steps/window/Plan.md": "e0cd485d42c75b655bf72c30e2006ebbd6f2eded549a37590df4d537a835cd76",
    "steps/sample/Plan.md": "6dbead99aa0e0df5f9c16a7c7f7ac54eafaf6a28fa264e61bc4ee2e31d697135",
    "steps/diagnosis/Plan.md": "fe196c85e61651edabfcd26d161bfdf08a3e59287ac00e3a16da7f3dd4ecbe6d",
}
START = int(datetime(2026, 12, 29, 23, 23, tzinfo=UTC).timestamp())
END = int(datetime(2026, 12, 29, 23, 53, tzinfo=UTC).timestamp())
MARKET = ("dex", "confirmed", "covered", "same_mint", "same_pool", "source")
VOTES = ("migration", "rug", "macro", "veto")


def _require(ok, why):
    if not ok:
        raise ValueError(why)


def _time(t):
    return type(t) is int or (type(t) is Decimal and t.is_finite())


def _market(row):
    at, checked = row.get("at"), row.get("migration_at")
    return (all(row.get(k) is True for k in MARKET)
            and all(type(row.get(k)) is int and row[k] > 0 for k in ("asset", "pool"))
            and row["asset"] != row["pool"]
            and _time(at) and _time(checked) and 0 <= at - checked <= 90)


def _preliminary(row):
    """Price evidence can be examined before a positive Macro vote exists."""
    return _market(row) and row.get("migration") is True and row.get("rug") is True


def _qualifies(row):
    """A candidate for independent confirmation, never an authorization."""
    return _preliminary(row) and row.get("macro") is True and row.get("veto") is False


def _audit(rows):
    _require(type(rows) is list and rows, "Missing observations")
    identities = set()
    previous = None
    for i, row in enumerate(rows):
        _require(type(row) is dict and type(row.get("i")) is int and row["i"] == i,
                 "Missing or reordered observation")
        _require(all(type(row.get(k)) is bool for k in MARKET + VOTES), "Incomplete or ambiguous flags")
        _require(all(type(row.get(k)) is int and row[k] > 0 for k in ("cycle", "pool", "asset")),
                 "Missing anonymous identity")
        _require("migration_at" in row and (row["migration_at"] is None or _time(row["migration_at"])),
                 "Invalid migration timestamp")
        _require(_time(row.get("at")) and START <= row["at"] < END, "Outside study interval")
        if previous:
            _require(previous["cycle"] <= row["cycle"] and 0 <= row["at"] - previous["at"] <= 120,
                     "Sequence or coverage failure")
        key = row["cycle"], row["asset"], row["pool"]
        _require(key not in identities, "Repeated market in one cycle")
        identities.add(key)
        previous = row
    _require(rows[0]["at"] - START <= 90 and END - rows[-1]["at"] <= 90, "Incomplete window")
    preliminary = [r for r in rows if _preliminary(r)]
    qualifying = [r["i"] for r in preliminary if _qualifies(r)]
    return dict(observations=len(rows), verified_market=sum(map(_market, rows)),
                preliminary=len(preliminary), macro_yes=sum(r["macro"] for r in rows),
                both_risk_yes=sum(r["rug"] and r["macro"] for r in rows),
                vetoes=sum(r["veto"] for r in rows), qualifying=len(qualifying),
                first=qualifying[0] if qualifying else None,
                scope="A preliminary match permits price inspection. Discovery requires both risk "
                      "votes, no veto and independent confirmation. Source flags are projected.")


def proof() -> dict:
    base = Path(__file__).resolve().parents[3]
    for path, pin in SOURCES.items():
        raw = (base / path).read_bytes()
        _require(sha256(raw).hexdigest() == pin, "Changed sealed evidence")
        if path == "steps/window/Rows.json":
            rows = json.loads(raw, parse_float=Decimal)
    return _audit(rows)
