"""Explain the article filters on a checked opening. No file, clock or network calls."""
from collections import Counter, defaultdict
from datetime import datetime
import re


CORE = frozenset("AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split())
PANEL = CORE | {"TEVA", "VNQ", "SPY"}
LABELS = ("fiscal.ai", "benzinga")
STAMP = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,9}))?(?:Z|\+00:00)")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def ns(value):
    match = STAMP.fullmatch(value) if type(value) is str else None
    require(match is not None, "UTC time required")
    delta = datetime.fromisoformat(match[1]) - datetime(1970, 1, 1)
    return (delta.days * 86400 + delta.seconds) * 10**9 + int((match[2] or "").ljust(9, "0"))


def issuer(name):
    return "Alphabet" if name in {"GOOG", "GOOGL"} else name


def summarize(page, received_at, since, prices=None):
    """Return aggregate counts only. prices maps checked passing symbols to source UTC."""
    seen, lower = ns(received_at), ns(since)
    require(0 < lower <= seen, "news window")
    require(type(page) is dict and set(page) == {"news", "more"} and type(page["more"]) is bool, "news page")
    rows = page["news"]
    require(type(rows) is list and len(rows) <= 50, "news page size")
    publishers = dict.fromkeys((*LABELS, "other_or_missing"), 0)
    versions, bad_ids, errors = defaultdict(set), set(), Counter()
    duplicates = 0
    for item in rows:
        row = item if type(item) is dict else {}
        key, source, tags = (row.get(k) for k in ("id", "source", "symbols"))
        known = type(source) is str and source in LABELS
        publishers[source if known else "other_or_missing"] += 1
        if type(key) is not int or not 0 < key < 2**63:
            errors["identifier"] += 1
            continue
        try:
            require(known, "publisher")
            created, revised = ns(row.get("created_at")), ns(row.get("updated_at"))
            require(0 < created <= revised <= seen, "chronology")
            require(type(tags) is list and 1 <= len(tags) <= 256 and
                    all(type(s) is str and re.fullmatch(r"[A-Z0-9.:-]{1,18}", s) for s in tags), "symbols")
        except ValueError as exc:
            errors[str(exc) if str(exc) in ("publisher", "symbols", "chronology") else "timestamp"] += 1
            bad_ids.add(key)
            continue
        version = (source, created, revised, frozenset(tags))
        duplicates += int(version in versions[key])
        versions[key].add(version)

    conflicts, valid, excluded = set(), {}, set()
    for key, history in versions.items():
        if len({v[:2] for v in history}) != 1 or len({v[2] for v in history}) != len(history):
            conflicts.add(key)
        elif key not in bad_ids:
            valid[key] = max(history, key=lambda v: v[2])
            for _, _, revised, tags in history:
                if revised >= lower:
                    excluded.update(map(issuer, tags & CORE))
    partial = page["more"] or len(rows) == 50
    complete = not (partial or errors or conflicts)
    out = dict(received=len(rows), publishers=publishers, possible_pagination=partial,
               invalid_rows=sum(errors.values()), invalid_row_reasons=dict(errors),
               invalid_ids=len(bad_ids | conflicts), conflicting_ids=len(conflicts),
               duplicate_revisions=duplicates, superseded=sum(len(versions[k])-1 for k in valid),
               distinct_valid_ids=len(valid), revised_latest=sum(c < u for _, c, u, _ in valid.values()),
               complete=complete, before_cutoff=None, old_original_updated_in_window=None,
               publications=None, outside_core=None, multiple_issuers=None, single_issuer=None,
               no_accepted_quote=None, quote_before_revision=None, priced_publications=None,
               mentions_excluded=None, control_issuers=None, reason="news incomplete")
    if not complete:
        return out

    current = [v for v in valid.values() if v[1] >= lower]
    core = [v for v in current if v[3] <= CORE]
    single = [v for v in core if len(set(map(issuer, v[3]))) == 1]
    out.update(before_cutoff=len(valid)-len(current),
               old_original_updated_in_window=sum(c < lower <= u for _, c, u, _ in valid.values()),
               publications=len(current), outside_core=len(current)-len(core),
               multiple_issuers=len(core)-len(single), single_issuer=len(single),
               mentions_excluded=sorted(excluded), reason="metadata only")
    if prices is None:
        return out
    require(prices.keys() <= CORE, "outside price roster")
    available = [v for v in single if v[3] & prices.keys()]
    timely = [v for v in available if any(ns(prices[s]) >= v[2] for s in v[3] & prices.keys())]
    controls = set(map(issuer, prices)) - excluded
    out.update(no_accepted_quote=len(single)-len(available),
               quote_before_revision=len(available)-len(timely),
               priced_publications=len(timely), control_issuers=len(controls),
               reason=("no new publications" if not current else "no single issuer" if not single
                       else "no fresh price after publication" if not timely
                       else "no distinct untagged comparison" if not controls else "paired"))
    return out


def breakdown(opening, first):
    """Explain PIP-608 source and checked dictionaries after independent validation.

    The caller owns the seal, price validation and ranking. This adds no selection.
    A withheld page has no supported issuer, timing or price denominator.
    """
    require(opening["slot"] == "opening" and opening["symbols"] == sorted(PANEL), "opening roster")
    require(opening["news_start"] == "2026-12-31T09:00:00Z" and
            ns("2026-12-31T15:00:00Z") <= ns(opening["news_seen"]) <= ns(opening["seen"])
            < ns("2026-12-31T15:03:00Z"), "opening times")
    panel, selection = first["panel"], first["selection"]
    rows = panel["rows"]
    require(len(rows) == len(PANEL) and {r["symbol"] for r in rows} == PANEL, "checked panel")
    prices = {r["symbol"]: r["source_utc"] for r in rows if r["status"] == "research price"}
    require(len(prices) == panel["research_prices"], "checked price count")
    out = summarize(opening["news_page"], opening["news_seen"], opening["news_start"], prices)
    require(panel["news_complete"] is out["complete"], "checked completeness")
    for key in ("received", "complete", "publications", "single_issuer", "priced_publications", "reason"):
        require(type(selection[key]) is type(out[key]) and selection[key] == out[key], "checked " + key)
    require(selection["mentions_excluded"] == (out["mentions_excluded"] or []), "checked mentions")
    return out
