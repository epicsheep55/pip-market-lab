"""Independent, offline filter oracle for the artificial dashboard inputs."""
from collections import Counter
from datetime import date
from decimal import Decimal
import re
import unicodedata

EN = {"US": "United States", "IL": "Israel", "JP": "Japan", "GB": "United Kingdom",
      "DE": "Germany", "FR": "France", "HK": "Hong Kong SAR China"}
FIELDS = ("symbol", "name", "country", "sector", "kind", "venue", "isin", "issuer_id", "source")
RAW = ("close", "delayed", "holding", "reference", "none")
ASOF = date(2026, 12, 30)


def fold(value):
    decomposed = unicodedata.normalize("NFKD", value).lower()
    return " ".join("".join(c for c in decomposed if unicodedata.category(c)[0] != "M").split())


def classification(row, cutoff=ASOF):
    value, code, day = row["price"], row["currency"], row["asof"]
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value) or Decimal(value) <= 0:
        return "unpriced"
    if not isinstance(code, str) or not re.fullmatch(r"[A-Z]{3}", code):
        return "unpriced"
    if not isinstance(day, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day):
        return "unpriced"
    try:
        if date.fromisoformat(day) > cutoff:
            return "unpriced"
    except ValueError:
        return "unpriced"
    if row["price_kind"] in ("close", "delayed"):
        return "market"
    if row["price_kind"] in ("holding", "reference"):
        return "other"
    return "unpriced"


def select(rows, *, q="", country="", region="all", sector=None, price="all",
           kind="all", source="all"):
    """Keep input order. An empty sector means unclassified and None means no restriction."""
    terms = fold(q).split()
    if region not in ("all", "US", "IL", "world"):
        raise ValueError("Unknown region")
    if price not in ("all", "market", "other", "unpriced", *RAW):
        raise ValueError("Unknown price filter")
    out = []
    for r in rows:
        c = r["country"]
        if region != "all" and region != (c if c in ("US", "IL") else "world"):
            continue
        if country not in (None, "", "all", c) or source not in (None, "", "all", r["source"]):
            continue
        if sector is not None and sector != (r["sector"] or ""):
            continue
        if kind not in (None, "", "all", r["price_kind"] if kind in RAW else r["kind"]):
            continue
        if price != "all" and price != (r["price_kind"] if price in RAW else classification(r)):
            continue
        if terms:
            index = fold(" ".join([*(r[k] or "" for k in FIELDS), EN.get(c, "")]))
            if not all(term in index for term in terms):
                continue
        out.append(r)
    return out


def counts(rows, **filters):
    subset = select(rows, **filters)
    groups = Counter(map(classification, subset))
    return {"total": len(subset), **{k: groups[k] for k in ("market", "other", "unpriced")}}


def sectors(rows, **filters):
    return dict(Counter(r["sector"] or "" for r in select(rows, **filters)))


def first(rows, size=25, **filters):
    return select(rows, **filters)[:size]
