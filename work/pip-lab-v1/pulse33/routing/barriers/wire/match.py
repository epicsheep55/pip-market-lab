"""Static US directory linkage only. A match is never confirmation of a release."""
import re


_TIMING = ("No verified market price", "Older SEC reference · estimated session")
_DESCRIPTORS = {"common": ("common stock", "common share", "common shares"),
                "ordinary": ("ordinary share", "ordinary shares")}
_BLOCKS = ("historical", "inactive", "stale", "freshness_conflict", "identity_conflict",
           "duplicate", "delisted", "suspended", "halted", "halt", "risk_hold", "is_stale")


def _clean(text):
    return (type(text) is str and text.strip() == text and "  " not in text
            and re.fullmatch(r"[A-Za-z0-9&'.,() /+-]{1,180}", text) is not None
            and re.search("[A-Za-z]", text) is not None
            and text.upper() not in ("UNKNOWN", "NULL", "N/A", "NONE"))


def _listing(issuer, symbol, row):
    if (row.get("country") != "US" or row.get("venue") != "XNAS" or row.get("symbol") != symbol
            or row.get("source") != "us_directory" or row.get("provider") != "nasdaq"
            or row.get("kind") != "common" or row.get("timing") not in _TIMING
            or any(row.get(k) != "N" for k in ("financial_status", "etf_flag", "nextshares"))):
        return None
    if (any(row.get(k, False) is not False for k in _BLOCKS)
            or row.get("active", True) is not True or row.get("status", "active_regular") != "active_regular"
            or row.get("warning") not in (None, "") or row.get("warnings") not in (None, [])
            or row.get("blocks") not in (None, []) or row.get("figi") is not None
            or "stage" in row or row.get("issues", []) != []):
        return None
    name, subtype, cik = row.get("name"), row.get("subtype"), row.get("issuer_id")
    if (type(name) is not str or not name.isascii() or name.count(" - ") != 1
            or type(subtype) is not str or type(cik) is not str
            or not re.fullmatch(r"sec:cik:[0-9]{10}", cik) or cik == "sec:cik:0000000000"):
        return None
    legal, description = name.split(" - ")
    if legal != issuer or description.lower() not in _DESCRIPTORS.get(subtype, ()):
        return None
    return dict(country="US", venue="XNAS", symbol=symbol, instrument_id=cik)


def match(issuer, venue, symbol, rows):
    """Return a single review reference or None. No ticker or issuer fallback."""
    if (not _clean(issuer) or type(venue) is not str or venue not in ("Nasdaq", "NASDAQ", "XNAS")
            or type(symbol) is not str or not re.fullmatch("[A-Z][A-Z0-9]{0,7}", symbol)
            or type(rows) is not list):
        return None
    found = None
    for row in rows:
        if type(row) is not dict:
            return None
        if row.get("country") == "US" and row.get("symbol") == symbol:
            if found is not None:
                return None
            found = row
    return None if found is None else _listing(issuer, symbol, found)
