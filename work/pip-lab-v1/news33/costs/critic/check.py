"""Offline Fed/BOI macro chronology and identity checks. No source retrieval."""
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit
import re


_KEYS = frozenset((
    "id", "issuer", "listings", "category", "headline", "fact", "watch", "url",
    "source", "published_date", "published_utc", "seen_utc", "related_date", "supersedes",
))
_FED = {"www.federalreserve.gov"}
_BOI = {"www.boi.org.il"}
_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_RATE = re.compile(r"\b(?:policy |interest |target )?rate (?:at|to|of|was|is|by) "
                   r"(\d+(?:[.,]\d+)?)", re.I)
_FED_DOCUMENT = "https://www.federalreserve.gov/newsevents/pressreleases/monetary20261209a.htm"
_BOI_DOCUMENT = ("https://www.boi.org.il/en/communication-and-publications/press-releases/"
                 "the-monetary-committee-decides-on-november-23-2026-to-keep-the-interest-"
                 "rate-unchanged-at-325-percent/")
_CLOCKS = {
    _FED_DOCUMENT: ("2026-12-09", "2026-12-09T19:00:00Z", "2026-12-30T16:04:52Z", None),
    _BOI_DOCUMENT: ("2026-11-23", None, "2026-12-30T16:05:32Z", "2027-01-04"),
}


def _need(test, detail):
    if not test:
        raise ValueError(detail)


def _day(value):
    _need(type(value) is str and len(value) == 10, "expected native day")
    result = date.fromisoformat(value)
    _need(result.isoformat() == value, "noncanonical day")
    return result


def _clock(value):
    _need(type(value) is str and re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value),
        "expected second-resolution UTC")
    return datetime.fromisoformat(value)


def _identity(row):
    url = row["url"]
    source = urlsplit(url)
    _need(source.scheme == "https" and source.netloc in (_FED | _BOI)
          and source.path.strip("/") and not source.fragment and "\\" not in url
          and not any(c.isspace() for c in url), "unapproved document locator")
    fed = source.netloc in _FED
    label = "Federal Reserve" if fed else "Bank of Israel"
    _need(row["issuer"] == row["source"] == label, "agency and host conflict")
    if fed:
        _need(source.path.rstrip("/").lower() != "/monetarypolicy/fomccalendars.htm",
              "calendar update is context only")
    if url in _CLOCKS:
        evidence = row["published_date"], row["published_utc"], row["seen_utc"], row["related_date"]
        _need(evidence == _CLOCKS[url], "conflict with supplied timing evidence")
    return fed, (source.netloc.removeprefix("www."), source.path.rstrip("/"), source.query)


def _validate(events):
    _need(type(events) is list, "array required")
    docs = set()
    ids = {}
    for row in events:
        _need(type(row) is dict and set(row) == _KEYS, "event fields")
        _need(row["category"] == "macro" and type(row["listings"]) is list
              and not row["listings"], "no company link")
        for k, v in row.items():
            if k == "listings" or v is None and k in ("related_date", "published_utc", "supersedes"):
                continue
            _need(type(v) is str and v.strip() and len(v) <= 240
                  and v.isprintable() and not re.search(r"[<>]", v), "plain " + k)
        key = row["id"]
        _need(len(key) <= 64 and _SLUG.fullmatch(key) and key not in ids, "id")
        fed, doc = _identity(row)
        _need(doc not in docs, "duplicate disclosure")
        docs.add(doc)
        day = _day(row["published_date"])
        seen = _clock(row["seen_utc"])
        # Plausibility window only. Never derive a particular release time
        # or decide which daylight-saving rule applied from a date alone.
        offsets = (-5, -4) if fed else (2, 3)
        _need(any(day <= (seen + timedelta(hours=h)).date() for h in offsets),
              "native day after observation")
        stamp = None if row["published_utc"] is None else _clock(row["published_utc"])
        if stamp is not None:
            _need(stamp <= seen, "release after observation")
            _need(any(day == (stamp + timedelta(hours=h)).date() for h in offsets),
                  "release clock inconsistent with local date")
        if row["related_date"] is not None:
            related = _day(row["related_date"])
            _need(related != day, "redundant related day")
            if related > seen.date() + timedelta(days=1):
                wording = (row["headline"] + " " + row["fact"]).lower()
                _need(re.search(r"\b(?:upcoming|plans?|planned|schedules?|scheduled|"
                                r"expected|calendar|will|slated|tentative|future|next|set for)\b",
                                wording), "future date needs prospective wording")
        for m in _RATE.finditer(row["fact"]):
            _need(re.match(r"\s*(?:%|percent\b|percentage points?\b|basis points?\b|bps?\b)",
                           row["fact"][m.end():], re.I), "unlabelled rate")
        ids[key] = fed, day, stamp
    for row in events:
        prior = row["supersedes"]
        if prior is not None:
            _need(prior in ids and prior != row["id"], "supersession target")
            old, earlier, t1 = ids[prior]
            new, later, t2 = ids[row["id"]]
            _need(old == new and (earlier < later or
                  earlier == later and t1 is not None and t2 is not None and t1 < t2),
                  "unestablished order")


def _controls():
    a = dict(id="synthetic-fed", issuer="Federal Reserve", category="macro", listings=[],
             headline="Fictional calendar", fact="A meeting is scheduled for next year.",
             watch="Check for a later release.", source="Federal Reserve",
             url="https://www.federalreserve.gov/fictional-calendar",
             published_date="2026-12-01", published_utc="2026-12-02T01:01:01Z",
             seen_utc="2026-12-30T10:00:00Z", related_date="2027-01-11", supersedes=None)
    b = dict(a, id="synthetic-boi", issuer="Bank of Israel", source="Bank of Israel",
             url="https://www.boi.org.il/fictional-rate", headline="Fictional rate",
             fact="The fictional policy rate was 3.25%.", published_date="2026-12-30",
             seen_utc="2026-12-29T22:01:00Z", published_utc=None, related_date=None)
    yield True, []
    yield True, [a, b]
    yield True, [dict(a, published_utc=None)]
    yield True, [dict(b, published_utc="2026-12-29T22:00:00Z")]
    yield True, [dict(b, fact="The fictional bank cut its policy rate by 25 basis points.")]
    yield True, [dict(a, id="synthetic-fed-two", url=a["url"] + "-amended",
                      published_date="2026-12-04", published_utc=None, supersedes=a["id"]), a]
    for field in a:
        yield False, [{k: v for k, v in a.items() if k != field}]
    for changes in (
        dict(listings=[dict(country="US", venue="XNAS", symbol="FAKE", instrument_id="sec:cik:0000000000")]),
        dict(listings=None), dict(listings={}), dict(category="guidance"), dict(ticker="FAKE"),
        dict(id="Fed"), dict(id="x"*65), dict(issuer=b["issuer"]), dict(source=b["source"]),
        dict(url=a["url"].replace(".gov/", ".gov.invalid/")), dict(url=b["url"]),
        dict(url=a["url"].replace("https:", "http:")), dict(url=a["url"] + "#part"),
        dict(published_date="2026-02-29"), dict(published_date="20261201"),
        dict(published_date=a["related_date"], related_date=a["published_date"], published_utc=None),
        dict(seen_utc=None), dict(seen_utc="2026-12-02T01:01:00Z"),
        dict(published_utc="2026-12-02T01:01:01"), dict(published_utc="2026-12-02T01:01:01.5Z"),
        dict(published_utc="2026-12-01T00:00:00Z"), dict(published_utc=a["seen_utc"]),
        dict(related_date=a["published_date"]), dict(related_date="2027-02-29"),
        dict(headline="Fictional result", fact="The committee decided to cut the rate."),
        dict(headline="<b>Plain</b>"), dict(fact="Two\nlines"), dict(watch="x"*241),
        dict(supersedes=a["id"]), dict(supersedes=b["id"]),
    ):
        yield False, [dict(a, **changes)]
    yield False, [dict(b, fact="The fictional policy rate was 3.25")]
    yield False, [dict(b, fact="The fictional policy rate was 3.25 local units")]
    yield False, [dict(b, fact="The policy rate was 3.25.")]
    yield False, [dict(b, fact="The policy rate was 3,25.")]
    yield True, [dict(b, fact="The policy rate was 3.25%.")]
    yield False, [dict(a, url="https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm")]
    yield False, [dict(a, url="https://www.federalreserve.gov/newsevents/pressreleases/monetary20261209a.htm",
                       published_date="2026-12-09", published_utc="2026-12-09T14:00:00Z")]
    yield False, [a, dict(a, id="new-id")]
    yield False, [a, dict(b, id=a["id"])]
    yield False, [a, dict(b, supersedes=a["id"])]
    yield False, [a, dict(a, id="different", url=a["url"] + "-other", supersedes=a["id"])]
    fed = dict(a, url=_FED_DOCUMENT, published_date="2026-12-09",
               published_utc="2026-12-09T19:00:00Z", seen_utc="2026-12-30T16:04:52Z",
               related_date=None)
    boi = dict(b, url=_BOI_DOCUMENT, published_date="2026-11-23",
               related_date="2027-01-04", seen_utc="2026-12-30T16:05:32Z",
               fact="The next decision is scheduled for January.")
    yield True, [fed, boi]
    for row in (dict(fed, related_date="2027-01-27"), dict(fed, published_utc=None),
                dict(fed, seen_utc=boi["seen_utc"]), dict(boi, seen_utc=fed["seen_utc"]),
                dict(boi, published_utc=boi["seen_utc"]), dict(boi, published_utc="2026-11-23T13:00:00Z"),
                dict(boi, published_date="2027-01-04", related_date="2026-11-23"),
                dict(boi, related_date=None)):
        yield False, [row]


def check(events):
    """Validate supplied records and return the separate synthetic case count."""
    for n, (expected, rows) in enumerate(_controls(), 1):
        try:
            _validate(rows)
        except ValueError as exc:
            if expected:
                raise AssertionError((n, str(exc))) from exc
        else:
            if not expected:
                raise AssertionError(("invalid synthetic record accepted", n))
    _validate(events)
    _need(all(row["url"] in _CLOCKS for row in events), "unverified additional source")
    return n
