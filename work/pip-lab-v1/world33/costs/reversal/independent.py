"""Byte-for-byte date and EUR-leg check for one named public ECB receipt.

The frozen receipt has one dated Cube per line. This deliberately narrow
reader is independent of XML tree parsing and never opens a file or URL.
"""

from datetime import date
from hashlib import sha256
import re


_PIN = "71d0e0b23df60f6bfc4fa8c629e48353be1fbfc2f37f002850c66b0d6231f8ce"
_DATE = re.compile(rb'<Cube time="([0-9]{4}-[0-9]{2}-[0-9]{2})">([^\r\n]*?)</Cube>')
_LEG = re.compile(rb'<Cube currency="(ILS|USD)" rate="([0-9]+(?:\.[0-9]+)?)"/>')


def check_xml(blob, rows) -> int:
    """Return the exact date count or reject incomplete or mismatched evidence."""
    if type(blob) is not bytes or sha256(blob).hexdigest() != _PIN:
        raise ValueError("Unexpected ECB receipt")
    if type(rows) is not list:
        raise ValueError("Expected a list of rate records")
    expected = {}
    for line in blob.splitlines():
        for day, block in _DATE.findall(line):
            stamp = day.decode("ascii")
            if date.fromisoformat(stamp).isoformat() != stamp or stamp in expected:
                raise ValueError("Invalid or duplicate ECB date")
            pairs = _LEG.findall(block)
            if len(pairs) != 2 or {k for k, _ in pairs} != {b"ILS", b"USD"}:
                raise ValueError("Expected one ILS and one USD rate per date")
            legs = dict(pairs)
            expected[stamp] = (legs[b"ILS"].decode("ascii"), legs[b"USD"].decode("ascii"))
    if len(expected) != 63 or len(expected) != blob.count(b"<Cube time="):
        raise ValueError("Incomplete original date coverage")

    seen = set()
    for row in rows:
        if (type(row) is not dict or set(row) != {"date", "ils_per_eur", "usd_per_eur"}
                or not all(type(v) is str for v in row.values())):
            raise ValueError("Expected the three original text fields")
        stamp = row["date"]
        if stamp in seen or expected.get(stamp) != (row["ils_per_eur"], row["usd_per_eur"]):
            raise ValueError("Duplicate date, unknown date or incorrect currency legs")
        seen.add(stamp)
    if seen != expected.keys():
        raise ValueError("Missing rate dates")
    return len(seen)
