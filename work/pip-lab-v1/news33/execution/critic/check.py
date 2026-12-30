"""Closed-directory ambiguity counts and invented identity challenges. No feed access."""
from collections import Counter
from datetime import date
from hashlib import sha256
from pathlib import Path
import json
import re

LIST = Path(__file__).resolve().parents[3] / "world33/operator/Listings.json"
PIN = "09dade6c1ea15d86d413f2af021b76d94026001c866db32d2498b69f8237db21"
KEYS = ("country", "venue", "symbol", "issuer_id")


def _common(row):
    issuer = row.get("issuer_id")
    return (row.get("country") == "US" and row.get("venue") == "XNAS"
            and row.get("kind") == "common" and row.get("subtype") in ("common", "ordinary")
            and row.get("etf_flag") == row.get("nextshares") == "N"
            and type(issuer) is str and bool(re.fullmatch("sec:cik:[0-9]{10}", issuer)))


def _simulation(archives, evidence, day):
    """A deliberately narrow necessary-condition test with synthetic identity witnesses."""
    if type(day) is not date or type(evidence) is not dict:
        return False
    if any(type(evidence.get(k)) is not str or not evidence[k].strip() for k in KEYS + ("issuer",)):
        return False
    current = [r for r in archives if all(r.get(k) == evidence[k] for k in KEYS[:3])
               and type(r.get("start")) is date and type(r.get("end")) is date
               and r["start"] <= day < r["end"]]
    return (len(current) == 1 and _common(current[0]) and current[0].get("active") is True
            and all(current[0].get(k) == evidence[k] for k in ("issuer_id", "issuer"))
            and current[0].get("kind") == evidence.get("kind")
            and current[0].get("subtype") == evidence.get("subtype"))


def _cases():
    day = date(2026, 12, 30)
    old_day = date(2026, 6, 1)
    base = dict(country="US", venue="XNAS", symbol="TEST", issuer_id="sec:cik:0000000001",
                issuer="Example Synthetic One", kind="common", subtype="common")
    latest = dict(base, start=date(2026, 7, 1), end=date(2027, 1, 1), active=True,
                  etf_flag="N", nextshares="N")
    former = dict(latest, issuer="Example Synthetic Two", issuer_id="sec:cik:0000000002",
                  start=date(2026, 1, 1), end=latest["start"])
    prior = {k: former[k] for k in base}
    archives = [former, latest]
    assert _simulation(archives, base, day)
    assert _simulation(archives, prior, old_day)
    assert _simulation(archives, base, latest["start"])
    refusals = [
        (archives, prior, day), (archives, base, old_day), (archives, prior, latest["start"]),
        (archives, base, latest["end"]), (archives, base, None),
        ([latest, latest], base, day), ([latest, former | {"end": latest["end"]}], base, day),
        ([latest | {"active": False}], base, day), ([latest | {"start": None}], base, day),
        (archives, {"symbol": "TEST"}, day), (archives, {"issuer_id": base["issuer_id"]}, day),
    ]
    for key, value in (("symbol", "TEST.W"), ("symbol", "test"), ("issuer", "Example Synthetic"),
                       ("issuer_id", former["issuer_id"]), ("issuer_id", 1), ("country", "IL"),
                       ("venue", "XTAE"), ("kind", "other"), ("subtype", "warrant")):
        refusals.append((archives, base | {key: value}, day))
    for change in (dict(kind="fund", subtype="etf"), dict(kind="unknown", subtype="issuer_only"),
                   dict(kind="preferred", subtype="preferred"), dict(kind="adr", subtype="adr"),
                   dict(kind="other", subtype="unit"), dict(subtype="right"), dict(etf_flag="Y"),
                   dict(nextshares="Y"), dict(issuer_id="sec:cik:1"), dict(country="IL", venue="XTAE")):
        refusals.append(([latest | change], base | change, day))
    for i, test in enumerate(refusals):
        assert _simulation(*test) is False, i
    return {"synthetic_positive": 3, "synthetic_refused": len(refusals)}


def check():
    body = LIST.read_bytes()
    assert sha256(body).hexdigest() == PIN
    directory = json.loads(body)
    assert directory["generated_utc"] == "2026-12-30T15:44:27Z"
    rows = directory["rows"]
    assert len(rows) == len({tuple(r[k] for k in KEYS[:3]) for r in rows}) == 11624
    symbols = Counter(r["symbol"] for r in rows)
    us = {r["symbol"] for r in rows if r["country"] == "US"}
    il = {r["symbol"] for r in rows if r["country"] == "IL"}
    nas = [r for r in rows if r["country"] == "US" and r["venue"] == "XNAS"]
    ids = Counter(r["issuer_id"] for r in nas if _common(r))
    facts = dict(rows=len(rows), repeated_symbols=sum(n > 1 for n in symbols.values()),
                 affected_rows=sum(n for n in symbols.values() if n > 1),
                 us_il_symbol_overlap=len(us & il), xnas=len(nas),
                 xnas_missing_issuer=sum(not r.get("issuer_id") for r in nas),
                 common_with_id=sum(ids.values()), repeated_common_issuer=sum(n > 1 for n in ids.values()),
                 affected_common_rows=sum(n for n in ids.values() if n > 1))
    assert tuple(facts.values()) == (11624, 233, 472, 93, 5569, 1448, 3053, 16, 33)
    return facts | _cases() | dict(feed_reads=0, event_links=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
