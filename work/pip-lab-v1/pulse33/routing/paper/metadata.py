"""Offline news metadata only. The caller supplies trusted receipt clocks.

No article body, URL, page cursor, issuer identity inference, network or persistence.
The only names emitted are the fixed publisher, coverage and ticker labels below.
"""
from datetime import date, datetime
import re


PRIMARY = tuple("AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split())
REVIEW = ("TEVA", "SPY", "VNQ")
TRACKED = tuple(sorted(PRIMARY + REVIEW))
LABELS = ("benzinga", "fiscal.ai")
FIELDS = frozenset(("id", "source", "created_at", "updated_at", "symbols"))
_ISO = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,9}))?(?:Z|\+00:00)")
_TAG = re.compile(r"[A-Z0-9.:-]{1,18}")
_EPOCH = date(1970, 1, 1)
_SECOND = 1_000_000_000
DAY = 86400 * _SECOND


def ns(label):
    """Parse a strict explicit UTC clock without rounding through a float."""
    found = _ISO.fullmatch(label) if type(label) is str else None
    if not found:
        raise ValueError("Invalid UTC stamp")
    whole, fraction = found.groups()
    clock = datetime.fromisoformat(whole)
    seconds = ((clock.date() - _EPOCH).days * 86400 + clock.hour * 3600
               + clock.minute * 60 + clock.second)
    return seconds * _SECOND + int((fraction or "").ljust(9, "0"))


def _metadata(row, received):
    if row.keys() != FIELDS:
        raise ValueError("Invalid field set")
    source = row["source"]
    tags = row["symbols"]
    if type(source) is not str or source not in LABELS:
        raise ValueError("Unknown publisher")
    if type(tags) is not list or not 1 <= len(tags) <= 256 or not all(
            type(s) is str and _TAG.fullmatch(s) for s in tags):
        raise ValueError("Invalid tags")
    published, revised = ns(row["created_at"]), ns(row["updated_at"])
    if not 0 < published <= revised <= received:
        raise ValueError("Invalid publication or revision clock")
    return source, published, revised, frozenset(tags)


def _blank():
    return dict(research_only=True, orders=0, received=0, coverage="unavailable", partial=True,
                exact_repeats=0, superseded=0, conflict_ids=0, invalid_ids=0, omitted=0,
                older=0, expired_before_quote=0, unrelated=0, within_24h=0,
                source_counts=dict.fromkeys(LABELS, 0), mentions=dict.fromkeys(TRACKED, 0),
                selectable=[], observed=[], review_only=[])


def audit(records, *, seen, asof, more, status="ok"):
    """Count unique current IDs and distinct links per symbol at quote receipt.

    'seen' is news receipt UTC, 'asof' is quote receipt UTC. A non-final page
    leaves observed positives available for review but produces no candidates.
    """
    out = _blank()
    if type(records) is not list or type(status) is not str or status != "ok":
        return out
    out["received"] = len(records)
    if len(records) > 50:
        return out
    try:
        received, quote = ns(seen), ns(asof)
    except (TypeError, ValueError, OverflowError):
        return out
    if not 0 < received <= quote:
        return out
    groups = {}
    invalid = set()
    for row in records:
        if type(row) is not dict or type(row.get("id")) is not int or not 0 < row["id"] < 2**63:
            out["omitted"] += 1
            continue
        ident = row["id"]
        try:
            signature = _metadata(row, received)
        except (KeyError, TypeError, ValueError, OverflowError):
            invalid.add(ident)
            out["omitted"] += 1
            continue
        versions = groups.setdefault(ident, set())
        if signature in versions:
            out["exact_repeats"] += 1
        versions.add(signature)
    out["invalid_ids"] = len(invalid)
    for ident, versions in groups.items():
        # No tie-breaking between conflicting sources, origin clocks or same-time versions.
        if (len({item[:2] for item in versions}) != 1 or
                len({item[2] for item in versions}) != len(versions)):
            out["conflict_ids"] += 1
            continue
        if ident in invalid:
            continue
        out["superseded"] += len(versions) - 1
        source, published, _, tags = max(versions, key=lambda x: x[2])
        roster = tags.intersection(TRACKED)
        if not roster:
            out["unrelated"] += 1
            continue
        if quote - published > DAY:
            out["older"] += 1
            out["expired_before_quote"] += int(received - published <= DAY)
            continue
        out["source_counts"][source] += 1
        out["within_24h"] += 1
        for ticker in roster:
            out["mentions"][ticker] += 1
    out["observed"] = sorted(s for s in PRIMARY if out["mentions"][s])
    out["review_only"] = sorted(s for s in REVIEW if out["mentions"][s])
    partial = bool(more is not False or len(records) == 50 or out["omitted"] or out["conflict_ids"])
    out["partial"] = partial
    out["coverage"] = "partial" if partial else "complete"
    if not partial:
        out["selectable"] = out["observed"].copy()
    return out
