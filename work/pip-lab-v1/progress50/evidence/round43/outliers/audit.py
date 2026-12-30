"""Stage-local repetition counts for the sealed, anonymous public projection."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PATH = "steps/window/Rows.json"
SOURCES = {PATH:"81d49f7f978b99bd64f951aad278a314aad99205b63a84b20fdb329cc15f91e5"}
STAGES = ("all", "market", "preliminary", "usable", "qualifies")
MARKET = ("dex", "confirmed", "covered", "same_mint", "same_pool", "source")
FLAGS = MARKET + ("migration", "rug", "quote", "macro", "veto")


def _clock(value):
    return type(value) in (Decimal, int) and Decimal(value).is_finite() and value > 0


def _stages(row):
    yield "all"
    m = row["migration_at"]
    if (row["asset"] == row["pool"] or not all(row[key] for key in MARKET)
            or m is None or not 0 <= row["at"]-m <= 90):
        return
    yield "market"
    if not (row["migration"] and row["rug"]):
        return
    yield "preliminary"
    if not row["quote"]:
        return
    yield "usable"
    if row["macro"] and not row["veto"]:
        yield "qualifies"


def _count(rows):
    # Repeats are measured within the same stage, market and principal.
    # A distinct key identifies a combination, not an independent observation.
    totals = {group: {s:dict(rows=0,pools=0,variants=0,repeats=0) for s in STAGES}
              for group in ("all","exact50")}
    markets, variants = set(), set()
    for i, row in enumerate(rows):
        if type(row["i"]) is not int or row["i"] != i:
            raise ValueError("Missing or reordered observation")
        if any(type(row[k]) is not int or row[k] <= 0 for k in ("asset","pool","principal")):
            raise ValueError("Invalid anonymous key")
        if (not _clock(row["at"]) or row["migration_at"] is not None and not _clock(row["migration_at"])
                or any(type(row[k]) is not bool for k in FLAGS)):
            raise ValueError("Invalid clock or decision flag")
        groups = ("all","exact50") if row["principal"] == 500000 else ("all",)
        for stage in _stages(row):
            for group in groups:
                tally = totals[group][stage]
                pair = (group,stage,row["asset"],row["pool"])
                key = pair + (row["principal"],)
                tally["rows"] += 1
                if pair not in markets:
                    markets.add(pair)
                    tally["pools"] += 1
                if key in variants:
                    tally["repeats"] += 1
                else:
                    variants.add(key)
                    tally["variants"] += 1
    return totals


def proof():
    raw = (ROOT/PATH).read_bytes()
    if sha256(raw).hexdigest() != SOURCES[PATH]:
        raise ValueError("The anonymous projection changed")
    return _count(json.loads(raw, parse_float=Decimal))
