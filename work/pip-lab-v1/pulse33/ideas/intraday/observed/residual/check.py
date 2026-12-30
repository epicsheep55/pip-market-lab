"""Independent UTC timing only. No quote values or automatic exit input."""
from datetime import date
from hashlib import sha256
from pathlib import Path
import json
import re

HERE = Path(__file__).resolve().parent
PAPER = HERE.parents[3]/"operator/paper"
V2 = HERE.parents[1]/"v2"
ENTRY_PIN = "49ae70b2a90a5ceb7e656a6cc54267bfef1ba9edbff6b1194979bb91ccf24662"
STOCKS = "AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split()
SYMBOLS = sorted(STOCKS+["SPY","TEVA","VNQ"])
NS = 10**9
DAY = 86400*NS
GAP = 900*NS
BASE = date(2026,12,30).toordinal()*DAY
FLOOR = BASE+(17*3600+14*60)*NS
BEGIN = BASE+(17*3600+38*60)*NS
STAMP = re.compile(r"(\d{4}-\d\d-\d\d)T([01]\d|2[0-3]):([0-5]\d):([0-5]\d)(?:\.(\d{1,9}))?Z",re.ASCII)


def ns(text):
    match = STAMP.fullmatch(text) if type(text) is str else None
    if not match:
        raise ValueError("UTC timestamp missing or malformed")
    day,h,m,s,frac = match.groups()
    return date.fromisoformat(day).toordinal()*DAY + (int(h)*3600+int(m)*60+int(s))*NS + int((frac or "").ljust(9,"0"))


def stamp(t):
    day, clock = divmod(t,DAY)
    hour, left = divmod(clock,3600*NS)
    minute, left = divmod(left,60*NS)
    sec, tail = divmod(left,NS)
    return f"{date.fromordinal(day)}T{hour:02d}:{minute:02d}:{sec:02d}.{tail:09d}Z"


def project(packet):
    symbols = packet["symbols"]
    quotes = packet["quote_page"]["quotes"]
    if type(symbols) is not list or sorted(symbols)!=SYMBOLS or not set(quotes)<=set(SYMBOLS):
        raise ValueError("Roster mismatch")
    return {"symbols":symbols,"quote_seen":packet["quote_seen"],
            "quote_page":{"quotes":{s:{"t":r.get("t") if type(r) is dict else None} for s,r in quotes.items()}}}


def pin(packet):
    return sha256(json.dumps(project(packet),sort_keys=True,separators=(",",":")).encode()).hexdigest()


def clock_row(packet,symbol):
    seen = ns(packet["quote_seen"])
    raw = packet["quote_page"]["quotes"].get(symbol,{}).get("t")
    try:
        t = ns(raw)
    except ValueError:
        return None,None,["missing_source" if raw is None else "invalid_source"]
    age = seen-t
    reasons = []
    if min(t,seen)<=FLOOR:
        reasons.append("registration")
    if not all(x//DAY in (BASE//DAY,BASE//DAY+1) and 52200*NS<=x%DAY<75600*NS for x in (seen,t)):
        reasons.append("outside_session")
    if t//DAY!=seen//DAY:
        reasons.append("source_day")
    if age<0:
        reasons.append("future")
    elif age>30*NS:
        reasons.append("over_30s")
    return t,age,reasons


def compare(entry, exit_packet=None):
    """Pure timing projection. A true time test alone never certifies other required fields."""
    entry = project(entry)
    a = ns(entry["quote_seen"])
    out = dict(entry_seen=stamp(a),receipt_900_utc=stamp(a+GAP),
               paper_entry_window=BEGIN<=a<BEGIN+120*NS,rows=[])
    if exit_packet is not None:
        exit_packet = project(exit_packet)
        b = ns(exit_packet["quote_seen"])
        out.update(exit_seen=stamp(b),receipt_gap_ns=b-a,receipt_gap_ok=b-a>=GAP,
                   paper_exit_window=BEGIN+GAP<=b<BEGIN+GAP+120*NS,
                   paper_receipts_13_to_17=780*NS<=b-a<=1020*NS,
                   monotonic_evidence=False,supported=0,tighter=0)
    for s in STOCKS:
        t,x,one = clock_row(entry,s)
        row = dict(symbol=s,entry_age_ns=x,entry_blockers=one,
                   source_900_utc=None if t is None else stamp(t+GAP))
        if exit_packet is not None:
            u,y,two = clock_row(exit_packet,s)
            gap = None if t is None or u is None else u-t
            reasons = ["entry_"+v for v in one]+["exit_"+v for v in two]
            if b//DAY!=a//DAY:
                reasons.append("different_session")
            if b-a<GAP:
                reasons.append("receipt_gap")
            if gap is None:
                reasons.append("unknown_source_gap")
            elif gap<GAP:
                reasons.append("source_gap")
            row.update(exit_age_ns=y,exit_blockers=two,source_gap_ns=gap,
                       source_lower_bound_utc=None if t is None else stamp(max(t+GAP,b-30*NS)),
                       blockers=reasons,v2_utc_only=not reasons,
                       ages_within_10s=all(v is not None and 0<=v<=10*NS for v in (x,y)),
                       ages_within_5s=all(v is not None and 0<=v<=5*NS for v in (x,y)),
                       source_newer=gap is not None and gap>0)
        out["rows"].append(row)
    out["entry_age_counts"] = {str(k):sum(r["entry_age_ns"] is not None and 0<=r["entry_age_ns"]<=k*NS
                                          for r in out["rows"]) for k in (5,10,30,90)}
    if exit_packet is not None:
        out["v2_utc_only"] = sum(r["v2_utc_only"] for r in out["rows"])
        out["source_gap_ok"] = sum((r["source_gap_ns"] or 0)>=GAP for r in out["rows"])
        out["exit_age_counts"] = {str(k):sum(r["exit_age_ns"] is not None and 0<=r["exit_age_ns"]<=k*NS
                                             for r in out["rows"]) for k in (5,10,30,90)}
    return out


def check(exit_packet=None):
    if not __debug__:
        raise RuntimeError("Requires assertions")
    assert sha256((PAPER/"Plan.md").read_bytes()).hexdigest()=="ad68631e7887c19c9c651d893413e4e6b73db933dd08d9285bb8b5daa1fd2030"
    assert sha256((V2/"Plan.md").read_bytes()).hexdigest()=="9bfdbb4b254036adf8bd5bf8c29107f2533526534e43f5e1a9e9b447178b6605"
    with (PAPER/"Entry.json").open(encoding="utf-8-sig") as f:
        entry = project(json.load(f))
    assert pin(entry)==ENTRY_PIN
    result = compare(entry,exit_packet)
    assert result["receipt_900_utc"]=="2026-12-30T17:53:10.118269300Z"
    assert result["entry_age_counts"]=={"5":7,"10":10,"30":10,"90":11}
    return result


if __name__=="__main__":
    print(json.dumps(check(),indent=2))
