"""PIP-402. Offline comparison only. No input grants a price, trust or authority."""
import csv
from datetime import datetime
from decimal import Decimal
from functools import cache
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from typing import NamedTuple

LAB = Path(__file__).resolve().parents[2]
PINS = {
    "ideas/round47/Release.json": "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c",
    "costs/round49/Results.json": "64d738e079f619a1d95d6b1534d1115b09e9c7bbc5ece73ffaabff5596ead00b",
    "evidence/round47/Template.json": "f918d1174d17e9b196ae9fc66814538fc86e81283091c9e84c8204a25c2561bc",
    "evidence/round47/Results.json": "6b05bd5351be48f0314f9fbde35d226b026afb3866cf266641b781337d21edc7",
}


def _require(condition):
    if not condition:
        raise ValueError("inconsistent archived evidence")


def _sealed(name, pin=None):
    path = LAB / name
    _require(path.resolve() == path and path.is_relative_to(LAB))
    data = path.read_bytes()
    _require(sha256(data).hexdigest() == (pin or PINS[name]))
    return data


class _Record(NamedTuple):
    venue: str
    status: str
    ticker: str
    quote: str | None
    decision_ms: int
    sale_number: int | None
    net: Decimal | None
    principal: Decimal | None
    price: str | None


@cache
def _ledger():
    """Read the original records once, retain one immutable tuple per review."""
    release = json.loads(_sealed("ideas/round47/Release.json"))
    terms = json.loads(_sealed("costs/round49/Results.json"))
    _require(terms["separate_illustration"]["transferable"] is False)
    instruments = terms["instruments"]

    def rows(name):
        data = _sealed("ideas/round47/" + name, release["files"][name])
        return csv.DictReader(StringIO(data.decode("utf-8-sig")))

    def key(r):
        return tuple(r[k] for k in ("window", "feed", "micro", "decision"))

    sales, reviews, seen = {}, [], set()
    for i, s in enumerate(rows("Sales.csv"), 1):
        _require(key(s) not in sales)
        sales[key(s)] = i, s
    for r in rows("Reviews.csv"):
        k, symbol = key(r), r["symbol"]
        _require(k not in seen and bool(symbol) == (r["status"] != "blank"))
        seen.add(k)
        number, sale = sales.pop(k, (None, None))
        _require((sale is not None) == (r["status"] == "bought"))
        _require(sale is None or sale["symbol"] == symbol)
        currency = instruments[symbol]["denomination"] if symbol else None
        decision = datetime.fromisoformat(r["decision"])
        _require(decision.utcoffset() is not None and decision.utcoffset().total_seconds() == 0)
        reviews.append(_Record(r["feed"], r["status"], symbol, currency, int(decision.timestamp()) * 1000,
                               number, Decimal(sale["net"]) if sale else None,
                               Decimal(sale["buy"]) * Decimal(sale["units"]) if sale else None,
                               sale["buy"] if sale else None))
    _require(not sales and len(reviews) == 9744)
    return tuple(reviews)


@cache
def _projection():
    """Map the sealed synthetic artifact to local ordinals. No original identifiers leave."""
    template = "evidence/round47/Template.json"
    w = json.loads(_sealed(template))
    result = json.loads(_sealed("evidence/round47/Results.json"))
    _require(result["template"] == PINS[template] and result["task"] == "PIP-392")
    _require(result["result"] == dict(mode="synthetic-only", reason="synthetic_complete",
                                     complete_hypothesis=True, trusted=False, live_authority=False,
                                     official_credit=0, verified_trades=0))
    b = w["body"]
    row, h = b["rows"][b["selected"]], b["handoff"]
    screen, receipts = h["screen"], h["receipts"]
    _require(w["mode"] == "synthetic-only" and screen["reference_only"] is True)
    _require(row["same_mint"] is True and row["same_pool"] is True and row["dex"] == h["venue"])
    _require(screen["entered"] is False and screen["approved"] is False)
    # Scope declarations, synthetic signal and its knowledge time are added for
    # this exercise. They are not in the archived market's chain of custody.
    identity = dict(source_ref="example-1", mint=row["asset"], pool=row["pool"])
    route = dict(**identity, venue=h["venue"], network="solana", quote="USDC")
    shared = dict(**route, quote_decimals=6, program="spl", principal=screen["buy"]["input_raw"],
                  lot=screen["buy"]["minimum_raw"], ticker="EXAMPLE", price="0.50")
    when = receipts["buy"]["requested_at"] * 1000
    votes = {v["agent"] for v in row["votes"] if v["vote"] == "YES"}
    p = dict(
        signal=dict(**shared, origin="fictional", known_ms=when, decision_ms=when),
        market=dict(**shared, origin="first_party_fixture", migration_ms=row["migration_ms"],
                    captured_ms=row["market_ms"], verified=row["confirmed"], covered=row["covered"]),
        risk=dict(**identity, migration="MIGRATION" in votes, rug="RUG_GUARD" in votes,
                  macro="MACRO_CHIEF" in votes, veto=row["veto"], scan_ms=row["at_ms"],
                  recorded_ms=screen["at"] * 1000, review_ms=b["review_at"] * 1000))
    for side in ("buy", "sale"):
        r, q = receipts[side], screen[side]
        _require(q["expires_at"] is None and r["input_raw"] == q["input_raw"])
        p[side] = dict(**route, side=r["side"], requested_bps=r["requested_bps"],
                       requested_ms=r["requested_at"] * 1000, received_ms=r["received_at"] * 1000,
                       expires_ms=None, input_raw=q["input_raw"], output_raw=q["output_raw"],
                       minimum_raw=q["minimum_raw"])
    _require(p["sale"]["input_raw"] == shared["lot"])
    _require(_chronology(p))
    return json.dumps(p, sort_keys=True, allow_nan=False).encode()


def fixture():
    """Return a new disposable copy. Previously returned packets cannot set a baseline."""
    return json.loads(_projection())


def _chronology(p):
    s, m, b, e, v = (p[k] for k in ("signal", "market", "buy", "sale", "risk"))
    end = v["review_ms"]
    return (0 <= m["migration_ms"] <= m["captured_ms"] <= s["known_ms"] <= s["decision_ms"]
            <= b["requested_ms"] <= b["received_ms"] <= e["requested_ms"] <= e["received_ms"]
            <= v["scan_ms"] <= v["recorded_ms"] <= end
            and end - m["migration_ms"] <= 90000 and end - b["requested_ms"] <= 60000
            and e["requested_ms"] - b["requested_ms"] <= 12000
            and all(q["expires_ms"] is None or end < q["expires_ms"] for q in (b, e)))


def _out(reasons):
    return dict(fictional_match=not reasons, reasons=sorted(reasons), trusted=False,
                live_authority=False, verified_trades=0, official_credit=0)


def _reason(field):
    if field.endswith("_ms"):
        return "time_binding"
    if field in ("source_ref", "origin"):
        return "source_binding"
    if field in ("mint", "pool", "network", "program", "venue"):
        return field
    if field in ("quote", "quote_decimals"):
        return "quote_currency"
    if field in ("migration", "rug", "macro", "veto", "verified", "covered"):
        return "risk_coverage"
    if field in ("principal", "lot") or field.endswith("_raw"):
        return "raw_amount"
    return "receipt_profile"


def _object(value):
    return type(value) is dict and all(type(key) is str for key in value)


def compare(packet):
    """Test exact typed material fields against the independent fixed projection."""
    try:
        anchor = fixture()
    except (OSError, ValueError, KeyError):
        return _out({"reference_unavailable"})
    if not _object(packet) or packet.keys() != anchor.keys():
        return _out({"packet_shape"})
    reasons = set()
    clocks_readable = True
    for name, expected in anchor.items():
        given = packet[name]
        if not _object(given):
            reasons.add("section_shape")
            continue
        if given.keys() - expected.keys():
            reasons.add("unknown_field")
        for key, value in expected.items():
            if key in ("ticker", "price"):
                continue
            if key.endswith("_ms") and not (key in given and (type(given[key]) is int
                                             or (key == "expires_ms" and given[key] is None))):
                clocks_readable = False
            if key not in given or type(given[key]) is not type(value) or given[key] != value:
                reasons.add(_reason(key))
    if clocks_readable and "section_shape" not in reasons and not _chronology(packet):
        reasons.add("clock_order")
    return _out(reasons)


def assess_archived(review_ordinal, evidence=None):
    """Resolve an original review by 1-based data ordinal, never by mutable ticker.

    No supplied signal can override the pinned record. A copied fictional packet
    can only add candidate-level caveats to the original evidence gaps.
    """
    if type(review_ordinal) is not int or review_ordinal < 1:
        return _out({"unknown_review"})
    try:
        records = _ledger()
        if review_ordinal > len(records):
            return _out({"unknown_review"})
        rec = records[review_ordinal - 1]
        target = fixture()["market"]
    except (OSError, ValueError, KeyError):
        return _out({"reference_unavailable"})
    if not rec.ticker:
        return _out({"blank_review"})
    # Neither a CEX review nor its lot rules name the chain, token program,
    # canonical mint, exact pool, covered risk review or raw bidirectional lots.
    reasons = {"historical_only", "no_network", "no_mint_program", "no_pool", "no_asof_risk",
               "no_raw_lot_pair", "no_first_party_binding"}
    if rec.venue != target["venue"]:
        reasons.add("venue_mismatch")
    if rec.quote != target["quote"]:
        reasons.add("currency_mismatch")
    if rec.principal is None:
        reasons.add("no_modeled_purchase")
    elif rec.principal != Decimal(target["principal"]).scaleb(-target["quote_decimals"]):
        reasons.add("different_numeric_principal")
    if evidence is None:
        reasons.add("no_candidate_receipt")
    else:
        reasons.update("candidate_" + code for code in compare(evidence)["reasons"])
        signal = evidence.get("signal") if _object(evidence) else None
        if not _object(signal) or type(signal.get("decision_ms")) is not int or signal["decision_ms"] != rec.decision_ms:
            reasons.add("different_decision")
    return _out(reasons)
