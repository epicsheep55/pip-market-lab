"""Check the public first receipt and its 13 visible labels, without a browser."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re


FIRST = Path(__file__).resolve().parents[3] / "operator" / "First.json"
PIN = "ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517"
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def milliseconds(value):
    return int((Decimal(str(value)) * 1000).to_integral_value(rounding=ROUND_HALF_UP))


def receipt():
    blob = FIRST.read_bytes()
    require(sha256(blob).hexdigest() == PIN, "First receipt differs from the pinned bytes")
    first = json.loads(blob, parse_float=Decimal)
    c = first["counts"]
    require(first["cycle"] == 17738, "Unexpected first cycle")
    require(0 <= c["reports"] <= c["candidates"] <= 6, "Invalid report counts")
    require(c["requested"] + first["skipped"] == c["candidates"], "Invalid candidate total")
    require(c["complete"] + first["failed"] == c["requested"], "Invalid checked total")
    require(len(first["vote_counts"]) == c["candidates"], "Missing ballot count")
    require(first["published"] <= first["at"] and milliseconds(first["at"]) == c["now_ms"],
            "Inconsistent observation time")
    return first


def same(candidate, reference):
    if type(reference) is Decimal and type(candidate) is float:
        return Decimal(str(candidate)) == reference
    if type(candidate) is not type(reference):
        return False
    if type(reference) is dict:
        return (all(type(k) is str for k in candidate) and candidate.keys() == reference.keys()
                and all(same(candidate[k], reference[k]) for k in reference))
    if type(reference) is list:
        return len(candidate) == len(reference) and all(same(a,b) for a,b in zip(candidate,reference))
    return candidate == reference


def validate(record):
    """Reject a missing, changed or wrongly typed copy, even when values round alike."""
    require(same(record, receipt()), "Invalid first record or missing aggregate")
    return True


def labels():
    first = receipt()
    c = first["counts"]
    epoch = datetime(1970,1,1,tzinfo=timezone.utc)
    def instant(field):
        return epoch + timedelta(milliseconds=milliseconds(first[field]))
    def clock(field):
        value = instant(field)
        return value.strftime("%H:%M:%S.") + f"{value.microsecond // 1000:03d} UTC"
    date = instant("published")
    return {
        "cycle": str(first["cycle"]),
        "date": f"{date.day} {MONTHS[date.month-1]} {date.year}",
        "published": clock("published"), "observed": clock("at"),
        "reports": f"{c['reports']}/{c['candidates']}",
        "checked": f"{c['requested']}/{c['candidates']}",
        "pairs": str(c["complete"]), "skipped": str(first["skipped"]),
        "failed": str(first["failed"]), "vetoed": str(first["vetoed"]),
        "approved": str(first["approved"]), "workers": str(c["workers"]),
        "votes": " · ".join(map(str, first["vote_counts"])),
    }


class FirstLabels(HTMLParser):
    VOID = set("area base br col embed hr img input link meta param source track wbr".split())
    INERT = set("head template title script style noscript textarea select iframe canvas".split())

    def __init__(self, expected):
        super().__init__(convert_charrefs=True)
        self.expected = expected
        self.stack, self.seen = [], set()
        self.active = None

    def handle_starttag(self, tag, attrs):
        require(self.active is None, "First labels must contain only text")
        fields = [v for k,v in attrs if k == "data-first"]
        flags = dict(attrs)
        style = re.sub(r"\s", "", flags.get("style") or "").lower()
        hidden = (bool(self.stack and self.stack[-1][1]) or tag in self.INERT or "hidden" in flags
                  or (flags.get("aria-hidden") or "").strip().lower() == "true"
                  or bool(re.search(r"display:none|visibility:(?:hidden|collapse)|opacity:0(?:[;!]|$)",style)))
        if fields:
            key = fields[0]
            require(len(fields)==1 and key in self.expected and key not in self.seen,
                    "Unknown or repeated first label")
            require(not hidden and tag not in self.VOID, "First label hidden or empty")
            self.active = (key,tag,[])
        if tag not in self.VOID:
            self.stack.append((tag,hidden))

    def handle_data(self, data):
        if self.active is not None:
            self.active[2].append(data)

    def handle_comment(self, data):
        require(self.active is None, "First labels must contain only text")

    def handle_endtag(self, tag):
        if self.active is not None:
            key, opened, parts = self.active
            require(tag == opened, "Unclosed first label")
            require("".join(parts) == self.expected[key], "Mismatched first label " + key)
            self.seen.add(key)
            self.active = None
        for index in range(len(self.stack)-1,-1,-1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break


def check(html: str) -> bool:
    """Verify exactly one of each first label, returning True or raising ValueError."""
    require(type(html) is str, "Expected HTML text")
    parser = FirstLabels(labels())
    parser.feed(html)
    parser.close()
    require(parser.active is None and parser.seen == parser.expected.keys(), "Missing first labels")
    return True
