"""Sealed metadata only. Recount before comparing all eight-record permutations."""
from calendar import timegm
from collections import Counter
from datetime import datetime
from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
SEAL = "eafc7dce88e505e5bc7503057a352386628a2a67bfddb410e6d5f6d6efee2379"
SECOND = 10**9


def stamp(text):
    # This receipt uses UTC Z and whole seconds or nine fractional digits.
    if not text.endswith("Z"):
        raise ValueError("Unexpected UTC representation")
    seconds, _, fraction = text[:-1].partition(".")
    if fraction and not (len(fraction) == 9 and fraction.isdecimal()):
        raise ValueError("Unexpected precision")
    return timegm(datetime.strptime(seconds, "%Y-%m-%dT%H:%M:%S").timetuple()) * SECOND + int(fraction or 0)


def check():
    raw = (HERE / "../../../operator/paper/Entry.json").read_bytes()
    if sha256(raw).hexdigest() != SEAL:
        raise ValueError("Unexpected evidence")
    packet = json.loads(raw)
    page, receipt, at_quote = packet["news_page"], packet["news_seen"], packet["quote_seen"]
    del packet, raw
    rows = page["news"]
    if page["more"] is not False or len(rows) != 8 or len({r["id"] for r in rows}) != 8:
        raise ValueError("Unexpected page")
    now, later = stamp(receipt), stamp(at_quote)
    counted, ages = Counter(), []
    roster = set("AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP TEVA SPY VNQ".split())
    for row in rows:
        pub = stamp(row["created_at"])
        if (type(row["id"]) is not int or not 0 < row["id"] < 2**63 or row["source"] != "fiscal.ai"
                or not pub <= stamp(row["updated_at"]) <= now <= later <= pub + 86400 * SECOND):
            raise ValueError("Unusable article")
        counted.update(roster.intersection(row["symbols"]))
        ages.append(later - pub)
    if counted != Counter(AAPL=2, MSFT=2, AMZN=1, GOOG=1, NVDA=1, ONCY=1):
        raise ValueError("Unexpected roster")

    audit = run_path(str(HERE.parent / "metadata.py"))["audit"]
    kw = dict(seen=receipt, asof=at_quote, more=False)
    original = audit(rows, **kw)
    if (original["partial"] or original["within_24h"] != len(rows) or original["selectable"] != sorted(counted)
            or original["mentions"] != {s: counted[s] for s in roster}
            or original["source_counts"] != {"fiscal.ai": 8, "benzinga": 0}):
        raise ValueError("Counting mismatch")
    orders = 0
    for permutation in permutations(rows):
        if audit(list(permutation), **kw) != original:
            raise ValueError("Ordering affected output")
        orders += 1
    return dict(articles=len(rows), tags=dict(sorted(counted.items())), permutations=orders,
                receipt_gap_ns=later-now, min_age_at_quote_ns=min(ages), max_age_at_quote_ns=max(ages),
                min_age_at_news_ns=min(ages)-(later-now), max_age_at_news_ns=max(ages)-(later-now))


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
