"""Frozen stock investigations and their first two post-decision close observations.

Public inputs are bytes and explicit UTC receipt cutoffs. No paths, clock reads,
actions or persistence. A supplied pair remains an unverified declaration.
"""
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path


LAB = Path(__file__).resolve().parents[2]
DECISION = "2026-12-30T16:10:00Z"
PINS = {
    "desks33/operator/StockReview.json": "1099a5f31eeaafc0ca0966ea57664397cc938e166218fedc8b4adcf8d9499736",
    "desks33/windows/windows.py": "ce127388b80471329c378ea81a249a933b1c647d432bb23ed43c4438c5c632ab",
    "news33/routing/identity.py": "d12d4bb1c381a6ae712c3862c47ac00c191e8764b0501d7ec3dcddc69551502e",
    "world33/operator/Listings.json": "09dade6c1ea15d86d413f2af021b76d94026001c866db32d2498b69f8237db21",
    "world33/operator/scan.py": "6eacc0e0878905b6c79c232ab84f8ef9465ad47cc51f4acbf499d668f0be17ba",
    "world33/year_turn/importer.py": "8f1073129407c6166c6c0c95f90686e97152c0f0ca7194e653f1a9c8f3ce40f7",
    "world33/year_turn/sessions.py": "82ac8694b415ba48aca034a11ae9b1dff97bd9bccb66524a233d689b62f09201",
}
_CLOSED = ("archive","risk_hold")
_KEY = ("country","venue","symbol","instrument_id")


def _need(condition):
    if not condition:
        raise ValueError("Evidence does not match the frozen study")


def _instant(text):
    _need(type(text) is str and re.fullmatch(
        r"20(?:26|27)-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z", text))
    return datetime.fromisoformat(text)


@lru_cache(maxsize=1)
def _snapshot():
    for name, digest in PINS.items():
        path = LAB/name
        _need(path.resolve()==path and path.is_file() and sha256(path.read_bytes()).hexdigest()==digest)
    review = json.loads((LAB/"desks33/operator/StockReview.json").read_bytes())
    records = json.loads((LAB/"world33/operator/Listings.json").read_bytes())["rows"]
    resolve = run_path(str(LAB/"news33/routing/identity.py"))["resolve"]
    next_session = run_path(str(LAB/"desks33/windows/windows.py"))["session_window"]
    clock = run_path(str(LAB/"world33/year_turn/sessions.py"))
    scanner = run_path(str(LAB/"world33/operator/scan.py"))
    importer = scanner["module"]("year_turn/importer.py")
    _need(review["asof"]==DECISION and review["live_authority"] is False)
    _need(len(review["events"])==24 and len(review["stocks"])==20)
    links, ids = defaultdict(dict), set()
    for event in review["events"]:
        _need(event["id"] not in ids and event["state"]=="current")
        _need(_instant(event["seen_utc"])==_instant(event["available_utc"])<=_instant(DECISION))
        ids.add(event["id"])
        for key in resolve(event,records):
            links[key[:3]][event["id"]] = key[3]
    _need(len(links)==20 and sum(map(len,links.values()))==26)
    windows = {}
    for country in ("US","IL"):
        first = next_session(country,DECISION)
        second = next_session(country,first["end_utc"])
        third = next_session(country,second["end_utc"])
        previous = DECISION
        for session in (first,second,third):
            end = clock["session"](country,session["day"])
            _need(session["status"]=="scheduled" and end is not None)
            _need(_instant(previous)<_instant(session["start_utc"])<_instant(session["end_utc"]))
            _need(session["end_utc"]==end["end_utc"] and session["session_kind"]==end["session_kind"])
            previous = session["end_utc"]
        _need(clock["previous"](country,second["day"])==first["day"])
        _need(clock["previous"](country,third["day"])==second["day"])
        windows[country] = dict(first=first,second=second,
            available_after_utc=second["end_utc"], expires_utc=third["end_utc"])
    slots = {}
    for stock in review["stocks"]:
        slot = tuple(stock[k] for k in _KEY[:3])
        binding = links[slot]
        _need(stock["first_considered_utc"]==DECISION and stock["session"]==windows[slot[0]]["first"])
        _need(stock["research_only"] is True and stock["ready_to_trade"] is False and stock["orders"]==0)
        _need(len(stock["documents"])==len(binding) and set(stock["documents"])==binding.keys())
        _need(len(set(binding.values()))==1 and stock["latest"] in binding)
        _need(not stock["blocks"] or stock["stage"]=="risk_hold")
        key = slot+(binding[stock["latest"]],)
        _need(key not in slots)
        slots[key] = dict(zip(_KEY,key)) | dict(kind=stock["kind"],stage=stock["stage"],
                blocks=stock["blocks"],gaps=stock["gaps"],research_only=True)
    _need(Counter(s["stage"] for s in slots.values())=={
        "risk_hold":4, "archive":6, "context":9, "investigate":1})
    return slots, windows, importer


def _read_packet(packet, limit, market, synthetic):
    """Return observations only after the entire supplier batch passes."""
    slots, windows, reader = _snapshot()
    if packet is None:
        return "missing", {}, None
    if type(packet) is not tuple or len(packet)!=3:
        return "rejected", {}, None
    prices, roster, captured = packet
    try:
        at = _instant(captured)
        _need(_instant(DECISION)<=at<=limit and at.year==2027)
        _need(type(prices) is bytes and type(roster) is bytes)
        _need(0<len(prices)<=reader["MAX_BYTES"] and 0<len(roster)<=reader["MAX_BYTES"])
        if synthetic:
            data = reader["_batch"](prices,roster,captured,synthetic=True)
        else:
            data = reader["import_with_roster"](prices,roster,captured)
        _need(data["status"]=="ok" and data["error_count"]==0 and data["realtime"] is False)
        _need(data["synthetic"] is synthetic and data["asof_utc"]==captured)
        _need(data["input_sha256"]==sha256(prices).hexdigest() and
              data["roster_sha256"]==sha256(roster).hexdigest())
        _need(0<len(data["rows"])==data["input_rows"]<=20)
        parsed = {}
        for row in data["rows"]:
            key = tuple(row[k] for k in _KEY)
            _need(key in slots and key not in parsed and row["kind"]==slots[key]["kind"])
            country = row["country"]
            _need(market is None or country==market)
            window = windows[country]
            _need(row["prior_asof"]==window["first"]["day"] and row["asof"]==window["second"]["day"])
            _need(row["asof"]==data["latest"][country])
            end = _instant(window["available_after_utc"])
            _need(end<at<_instant(window["expires_utc"]))
            _need(row["synthetic"] is synthetic and row["independently_verified"] is False)
            _need(row["source"]==("synthetic" if synthetic else "user_close"))
            _need(row["unit"]=="major" and row["adjustment"]=="unadjusted" and
                  row["continuity"]=="verified_no_actions" and row["price_kind"]=="close")
            for prefix in ("","roster_"):
                published = _instant(row[prefix+"published_utc"])
                receipt = _instant(row[prefix+"retrieved_utc"])
                _need(end<=published<=receipt<=at and receipt>end)
            receipt = max(row["retrieved_utc"],row["roster_retrieved_utc"],key=_instant)
            parsed[key] = {k:row[k] for k in ("prior_asof","asof","prior","price","currency","unit")} | dict(
                available_utc=receipt,batch_cutoff_utc=captured,independently_verified=False,
                evidence="synthetic" if synthetic else "supplier_declaration")
        return "reviewed",parsed,captured
    except (KeyError,ValueError,TypeError,IndexError,OSError,OverflowError,ArithmeticError):
        return "rejected",{},None


def _report(packets,cutoff,synthetic):
    _need(type(synthetic) is bool)
    slots, windows, _ = _snapshot()
    try:
        limit = _instant(cutoff)
        _need(limit>=_instant(DECISION))
    except ValueError:
        limit = None
    batches, pairs = {}, {}
    for country, packet in packets.items():
        state, records, capture = (_read_packet(packet,limit,country,synthetic)
                                   if limit else ("rejected",{},None))
        batches[country or "combined"] = dict(status=state,cutoff_utc=capture)
        pairs.update(records)
    states = {v["status"] for v in batches.values()}
    status = ("partial" if "reviewed" in states else "rejected") if "rejected" in states else (
        "reviewed" if "reviewed" in states else "missing")
    out = []
    for key, base in slots.items():
        window = windows[key[0]]
        row = deepcopy(base)
        pair = None
        if row["stage"] in _CLOSED:
            state, reason = row["stage"], "frozen_exclusion"
        elif key in pairs:
            state, reason, pair = "observed", None, pairs[key]
        else:
            state = "gap"
            batch = batches.get(key[0],batches.get("combined"))
            if batch["status"]=="rejected":
                reason = "batch_rejected"
            elif limit<=_instant(window["available_after_utc"]):
                reason = "not_yet_available"
            elif limit>=_instant(window["expires_utc"]):
                reason = "fixed_window_missed"
            else:
                reason = "missing_pair"
        out.append(row | dict(state=state,reason=reason,pair=pair))
    count = Counter(row["state"] for row in out)
    summary = {k:count[k] for k in ("observed","gap","risk_hold","archive")}
    _need(sum(summary.values())==20 and count["risk_hold"]==4 and count["archive"]==6)
    return dict(status=status,decision_utc=DECISION,cutoff_utc=cutoff if limit else None,
                synthetic=synthetic,research_only=True,independently_verified=False,
                orders=0,live_authority=False,summary=dict(denominator=20,**summary),
                batches=batches,windows=deepcopy(windows),observations=out)


def _follow(prices, roster, cutoff, *, synthetic):
    packet = None if prices is None and roster is None else (prices,roster,cutoff)
    return _report({None:packet},cutoff,synthetic)


def _follow_windows(*, us=None, il=None, cutoff, synthetic):
    return _report({"US":us,"IL":il},cutoff,synthetic)


def follow(prices=None, roster=None, cutoff=DECISION):
    """One complete authorized export, or no inputs for the frozen gap report."""
    return _follow(prices,roster,cutoff,synthetic=False)


def follow_windows(*, us=None, il=None, cutoff):
    """Replay separate market packets of (prices_bytes, roster_bytes, original_cutoff).

    The later aggregate cutoff cannot retroactively authenticate a file or receipt.
    A rejected market never contributes prices. The other market stays independent.
    """
    return _follow_windows(us=us,il=il,cutoff=cutoff,synthetic=False)
