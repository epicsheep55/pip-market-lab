"""Coverage audit for supplied isolated decisions. No price or portfolio calculation."""
import csv
import json
from collections import Counter
from datetime import datetime, timedelta, UTC
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
from itertools import product
from pathlib import Path

BASE = Path(__file__).resolve().parents[3] / "ideas/round39"
PIN = "dcc8f6604db197470b5f695e4029b87be5bd11a195aea0c2f15b890cabc0721b"
RECEIPT = "69c01342a9a0027b4bd9e9915c521181073ca9b7d65d0a0c1443936cea5cb3de"
START = {"full": datetime(2025, 8, 1, tzinfo=UTC), "restart": datetime(2026, 8, 1, tzinfo=UTC)}
END = datetime(2026, 12, 1, tzinfo=UTC)
FEEDS = ("kucoin", "binance")
FEES = ("0", "200")
PHASES = ("00", "06", "12", "18")
NAMES = set("BNB BTC ETH SOL TAO XRP ZEC".split())


def _verified(path, pin):
    data = path.read_bytes()
    if sha256(data).hexdigest() != pin:
        raise ValueError("pin mismatch: " + path.name)
    return data


def _calendar():
    agreement = json.loads(_verified(BASE / "Agreement.json", PIN))
    receipt = json.loads(_verified(BASE / "breadth/Receipt.json", RECEIPT))
    late = _verified(BASE / "breadth/Late.csv", receipt["files"]["Late.csv"])
    if late.decode("ascii").splitlines() != ["feed,decision,symbol,restart"] or receipt["late"] != 0:
        raise ValueError("unexpected late nominations")
    raw = _verified(BASE / "breadth/Schedule.csv", agreement["schedule"])
    nominations = {}
    counts = Counter()
    for r in csv.DictReader(StringIO(raw.decode("ascii"))):
        feed, stamp = r["feed"], r["decision"]
        d = datetime.fromisoformat(stamp)
        restart = int(d >= START["restart"])
        if (feed not in FEEDS or r["symbol"] not in NAMES or (feed, stamp) in nominations
                or d < START["full"] or d + timedelta(hours=25) >= END
                or d.hour % 6 or d.strftime("%Y-%m-%dT%H:00Z") != stamp
                or r["restart"] != str(restart)):
            raise ValueError("invalid pinned nomination")
        nominations[feed, stamp] = (r["symbol"], r["restart"], stamp[11:13],
                                    str((d - START["full"]).days % 2))
        counts["full|" + feed] += 1
        counts["restart|" + feed] += restart
    if counts != {k: v["nominations"] for k, v in agreement["calendar"].items()}:
        raise ValueError("pinned nomination totals disagree")
    for window, feed, fee in product(START, FEEDS, FEES):
        label = window + "|" + feed
        summary = receipt["summary"][label]
        checked = receipt["checked"][label + "|" + fee]
        if not (summary["late"] == 0 and summary["original"] == summary["eligible"]
                == counts[label] == checked["eligible"] and checked["blank"] + checked["eligible"]
                == checked["reviews"] == (END - START[window]).days * 4):
            raise ValueError("review clock mismatch")
    return agreement, nominations


def _clock(window, phase):
    first = START[window] + timedelta(hours=int(phase))
    n = (END - START[window]).days
    return sum(first + timedelta(days=i, hours=25) >= END for i in range(n))


def _one(row):
    terms, pick = row["terms"], row["symbol"]
    if set(terms) != NAMES or pick not in terms or int(row["missing"]) or int(row["unresolved"]):
        raise ValueError("incomplete nominee or peer coverage")
    counts, eligible = Counter(), {}
    for name, term in terms.items():
        if term["symbol"] != name or any(term[k] != row[k] for k in ("feed", "micro", "decision")):
            raise ValueError("wrong appointment")
        status = term["status"]
        counts[status] += 1
        if status == "ok":
            value = F(term["credit"]) - F(term["debit"])
            if not term["exit"] or value != F(term["net"]):
                raise ValueError("unsettled or inconsistent term")
            eligible[name] = value
        elif status not in ("close", "open") or any(term[k] for k in ("debit", "credit", "net", "exit")):
            raise ValueError("invalid refusal or unavailable peer")
    status = terms[pick]["status"]
    peers = set(eligible) - {pick}
    matched = status == "ok" and bool(peers)
    if (row["status"] != status or int(row["close"]) != counts["close"]
            or int(row["open"]) != counts["open"] or int(row["known_ok"]) != len(eligible)
            or int(row["peers"]) != len(peers) or sorted(row["peer_symbols"].split()) != sorted(peers)
            or (row["category"] == "matched") != matched
            or (row["category"] == "refused") != (status != "ok")):
        raise ValueError("decision and seven terms disagree")
    expected = (None, None, None)
    if matched:
        peer = sum((eligible[s] for s in peers), F(0)) / len(peers)
        expected = eligible[pick], peer, eligible[pick] - peer
    if tuple(row[k] for k in ("picked", "peer", "diff")) != expected:
        raise ValueError("incorrect matched inclusions or peer average")
    return dict(nominations=1, matched=int(matched), refused_close=int(status == "close"),
                refused_open=int(status == "open"), incomplete=0, missing=0, unresolved=0,
                sole=int(status == "ok" and not peers), none=int(not eligible),
                failed_with_peers=int(status != "ok" and bool(peers)),
                peer_orders=len(peers) if matched else 0, all_eligible_peers=len(peers),
                peer_close=counts["close"] - int(status == "close"),
                peer_open=counts["open"] - int(status == "open")), counts


def analyze(rows):
    agreement, nominations = _calendar()
    remaining = {(feed, stamp, fee): v for (feed, stamp), v in nominations.items() for fee in FEES}
    buckets = {k: Counter() for k in product(START, FEEDS, FEES, PHASES, ("all", "other"))}
    types = Counter()
    for r in rows:
        feed, fee = r["feed"], r["micro"]
        fields = tuple(r[k] for k in ("symbol", "restart", "phase", "parity"))
        if remaining.pop((feed, r["decision"], fee), None) != fields:
            raise ValueError("unexpected or duplicate decision")
        record, counts = _one(r)
        types.update(counts)
        for window in (("full", "restart") if r["restart"] == "1" else ("full",)):
            for group in (("all",) if r["symbol"] == "ZEC" else ("all", "other")):
                buckets[window, feed, fee, r["phase"], group].update(record)
    totals = Counter()
    for (window, _, _, _, group), counts in buckets.items():
        if window == "full" and group == "all":
            totals.update(counts)
    checked = agreement["verified"]
    if (remaining or types != agreement["types"] or totals["nominations"] != checked["decisions"]
            or totals["matched"] != checked["matched_comparisons"] or sum(types.values()) != checked["terms"]
            or totals["missing"] != checked["missing"] or totals["unresolved"] != checked["unresolved"]):
        raise ValueError("incomplete reconciliation to verified coverage")
    clocks = {(w, p): _clock(w, p) for w, p in product(START, PHASES)}
    results = {}
    for key, c in buckets.items():
        if not (c["nominations"] == c["matched"] + c["sole"] + c["refused_close"] + c["refused_open"]
                == c["matched"] + c["sole"] + c["none"] + c["failed_with_peers"]
                and 6 * c["nominations"] == c["peer_close"] + c["peer_open"] + c["all_eligible_peers"]):
            raise ValueError("coverage partition failed")
        results["|".join(key)] = dict(c, clock_excluded=0, late_slots=clocks[key[0], key[3]])
    return results
