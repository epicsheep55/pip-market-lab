"""Conservative security-name hints for a directory with an explicit Y/N ETF flag.

This is an issue classifier. It neither verifies issuer status nor accepts a missing flag.
"""

import re
import unicodedata


_INVALID = ("unknown", "invalid")
_UNRESOLVED = ("unknown", "unresolved")
_CONFLICT = ("unknown", "conflict")
_DASH = re.compile(r" +[-–—] +")
_WORD = re.compile(r"[^a-z0-9]+")
_ETF = re.compile(r"\b(?:etf|exchange traded fund)\b")
_ETN = re.compile(r"\b(?:etns?|exchange traded notes?)\b")
_ETP = re.compile(r"\b(?:etps?|exchange traded products?|commodity pool|grantor trust)\b")
_FUND = re.compile(r"\b(?:(?:closed end funds?|mutual fund|investment fund)\b|"
                   r"fund(?: inc| ltd| plc| trust)?(?:$| (?:common|shares?|units?|class)\b))")
_REIT = re.compile(r"\b(?:reit|real estate investment trust)\b")
_PREF = re.compile(r"\b(?:(?:preferred|preference|pref|pfd) (?:stock|shares?|shs|securities|units?)\b"
                   r"|(?:preferred|pfd)(?:$| (?:class|series)\b))")
_ADR = re.compile(r"\bamerican deposit[ao]ry (?:shares?|receipts?)\b|"
                  r"\b(?:adrs?|adss?)(?:$| (?:each|representing|class|of)\b)")
_DEPOSIT = re.compile(r"\bdeposit[ao]ry (?:shares?|receipts?)\b")
_DEBT = re.compile(r"\b(?:debt securities|(?:notes?|bonds?|debentures?)"
                   r"(?=$| (?:due|series due|maturing|convertible|exchangeable|20[0-9]{2})\b))\b")
_COMMON = re.compile(r"\b(?:(?:common|ordinary) (?:stock|shares?|shs|stk)|ord (?:shares?|shs)|"
                     r"(?:subordinate|multiple|limited|non) voting shares?)\b")
# The first outer instrument governs. A unit may itself contain a warrant
# and a warrant can mention the ordinary shares it could be exchanged for.
_OUTER = re.compile(r"\b(units?|warrants?|rights?|wts)\b(?=$| (?:each|that|to|of|for|on|at|due|class|series|"
                    r"representing|consisting|comprising|including|containing|exercisable|"
                    r"exp|expiration|expiring|expire|expires|entitling|convertible|exchangeable|with|[0-9]+)\b)")
_AMBIGUOUS = re.compile(r"\b(?:warrants?|rights?|units?|wts|bonds?|notes?|debentures?|debt|"
                        r"certificates?|options?|when issued|contingent value|subscription)\b")


def _words(text):
    return _WORD.sub(" ", text.lower()).strip()


def classify(name, etf):
    """Return a contract kind and a fixed subtype, never any part of the source text."""
    if (type(name) is not str or not 1 <= len(name) <= 512
            or type(etf) is not str or etf not in ("Y", "N")):
        return _INVALID
    text = unicodedata.normalize("NFC", name).strip(" ")
    if (not text or not text.isprintable() or text[0] in "=+-@"
            or any(c in text for c in "|<>\\{}")
            or any(c.isalpha() and "LATIN" not in unicodedata.name(c, "") for c in text)):
        return _INVALID
    full = _words(text)
    if (not re.search("[a-z]", full) or full in {"unknown", "n a", "null", "none", "security name"}
            or re.search(r"\b(?:test issue|file creation time)\b", full)):
        return _INVALID
    # A spaced dash is a common issuer/descriptor separator. An issuer name
    # alone cannot attest to a specific class of ordinary or preferred stock.
    issue = _words(_DASH.split(text)[-1])
    if not issue:
        return _INVALID
    product = _ETF.search(issue)
    note, etp = _ETN.search(issue), _ETP.search(issue)
    outer = _OUTER.search(issue)
    if outer and (not product or outer.start() < product.start()):
        if etf == "Y":
            return _CONFLICT
        tag = outer.group(1)
        return "other", "warrant" if tag == "wts" else tag.rstrip("s")
    if product:
        if etf != "Y" or note or etp:
            return _CONFLICT
        return "fund", "etf"
    if note or etp:
        return ("other", "etn" if note else "etp") if not (note and etp) else _CONFLICT
    if _DEBT.search(issue):
        return "other", "debt"
    if etf == "Y" and re.search(r"\bbond fund$", issue):
        return "fund", "etf"
    if _AMBIGUOUS.search(issue):
        return _UNRESOLVED
    preferred, adr = _PREF.search(issue), _ADR.search(issue)
    common = _COMMON.search(issue)
    if etf == "Y":
        if preferred or adr or common:
            return _CONFLICT
        if re.search(r"\b(?:bitcoin|ether|silver|gold|commodity|physical)\b.*\btrust\b", full):
            return "other", "etp"
        return "fund", "etf"
    if adr:
        return "adr", "adr_preferred" if preferred else "adr"
    deposit = _DEPOSIT.search(issue)
    if preferred:
        if common and not re.search(r"\bconvertible\b", issue):
            return _CONFLICT
        return "preferred", "depositary_preferred" if deposit else "preferred"
    if deposit:
        return "other", "depositary"
    if re.search(r"\blimited partner(?:ship)? interests?\b", issue):
        return "other", "partnership"
    if _FUND.search(full):
        return "fund", "fund"
    if _REIT.search(full):
        return "reit", "reit"
    if ("beneficial interest" in issue or re.search(r"\b(?:realty|property) trust\b", full)
            or re.search(r"\bclass \w+ .*\band class \w+\b", issue)):
        return _UNRESOLVED
    if common:
        return "common", "ordinary" if re.search(r"\b(?:ord|ordinary)\b", issue) else "common"
    return _UNRESOLVED
