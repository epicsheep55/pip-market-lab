"""Read one halt payload in memory. No source text, descriptions or clock times in output."""
from collections import Counter, defaultdict
from datetime import date,datetime,time
from email.utils import parsedate_to_datetime
from hashlib import sha256
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET

DIRECTORY=Path(__file__).resolve().parents[2]/"world33/operator/Listings.json"
DIRECTORY_PIN="09dade6c1ea15d86d413f2af021b76d94026001c866db32d2498b69f8237db21"
DAYS=("Mon","Tue","Wed","Thu","Fri","Sat","Sun")


def directory(seen_utc):
    raw=DIRECTORY.read_bytes()
    if sha256(raw).hexdigest()!=DIRECTORY_PIN:
        raise ValueError("changed listing inventory")
    known=json.loads(raw)
    if known["generated_utc"]>seen_utc:
        raise ValueError("inventory from the future")
    return [record for record in known["rows"] if record["country"]=="US"]


def _issuer(row,label):
    name,sep,kind=row["name"].partition(" - ")
    if not name or not sep:
        return False
    aliases={("common","Common Stock"):("Cmn","Common Stock"),
             ("adr","American Depositary Share"):("ADS","American Depositary Share"),
             ("adr","American Depositary Shares"):("ADS","American Depositary Shares"),
             ("common","Ordinary Shares"):("Ordinary Shares",)}
    # Outer blanks and an extra space do not identify an additional issuer.
    plain=" ".join(label.split())
    return any(plain==name+" "+suffix for suffix in aliases.get((row["kind"],kind),()))


def _pub(s):
    if not re.fullmatch(r"(?:[A-Z][a-z]{2}, )?[0-9]{1,2} [A-Z][a-z]{2} [0-9]{4} "
                        r"[0-9]{2}:[0-9]{2}:[0-9]{2} (?:GMT|UTC|[+-][0-9]{4})",s):
        raise ValueError("missing publication evidence")
    result=parsedate_to_datetime(s)
    if result.tzinfo is None or ("," in s and DAYS[result.weekday()]!=s[:3]):
        raise ValueError("ambiguous publication day")
    return result


def _day(s):
    if not re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{4}",s):
        raise ValueError("invalid date")
    return date(int(s[6:]),int(s[:2]),int(s[3:5]))


def parse(raw,seen_utc,inventory):
    if type(raw) is not bytes or not (0<len(raw)<=2_000_000):
        raise ValueError("unusable input")
    if type(seen_utc) is not str or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z",seen_utc):
        raise ValueError("invalid UTC receipt")
    seen=datetime.fromisoformat(seen_utc)
    text=raw.decode("utf-8-sig")
    if "\x00" in text or re.search(r"<!\s*(?:DOCTYPE|ENTITY)",text,re.I):
        raise ValueError("unsupported XML")
    try:
        rss=ET.fromstring(text)
    except ET.ParseError:
        raise ValueError("invalid XML") from None
    if rss.tag!="rss" or len(rss.findall("channel"))!=1:
        raise ValueError("unexpected feed")
    nodes=rss.findall("channel/item")
    if len(nodes)>2000:
        raise ValueError("item limit")
    by_symbol=defaultdict(list)
    issuer_count=Counter()
    for stock in inventory:
        if stock["country"]=="US":
            by_symbol[stock["symbol"]].append(stock)
            issuer_count[stock["issuer_id"]]+=1
    fields=("pubDate","HaltDate","HaltTime","IssueSymbol","IssueName","Market","ReasonCode",
            "ResumptionDate","ResumptionQuoteTime","ResumptionTradeTime")
    parsed=[]
    freq=Counter()
    for node in nodes:
        entry={}
        ambiguous=False
        for child in node:
            key=child.tag.rsplit("}",1)[-1]
            if key in fields:
                if key in entry or len(child):
                    ambiguous=True
                entry[key]=(child.text or "").strip()
        row={f:entry.get(f,"") for f in fields}
        clock=row["HaltTime"]
        # Identify equal effective clocks despite fractional formatting differences.
        if "." in clock:
            clock=clock.rstrip("0").rstrip(".")
        key=(row["IssueSymbol"],row["HaltDate"],clock)
        freq[key]+=1
        parsed.append((row,key,ambiguous))
    records=[]
    counts=Counter()
    chronology=Counter()
    screens=Counter()
    for row,key,ambiguous in parsed:
        if ambiguous:
            counts["conflicting_fields"]+=1
            continue
        if freq[key]>1:
            counts["duplicate_or_conflicting_item"]+=1
            continue
        try:
            pub=_pub(row["pubDate"])
            effective=_day(row["HaltDate"])
            if not re.fullmatch(r"[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?",row["HaltTime"]):
                raise ValueError("missing halt clock")
            time.fromisoformat(row["HaltTime"])
        except (ValueError,OverflowError):
            counts["missing_or_invalid_chronology"]+=1
            continue
        age=(seen.date()-pub.date()).days
        if pub>seen or age<0 or effective>seen.date():
            counts["future"]+=1
            continue
        if age>7 or (seen.date()-effective).days>7:
            counts["older_than_seven_days"]+=1
            continue
        chronology["within_screen"]+=1
        if row["ReasonCode"]!="M1":
            counts["outside_corporate_action_scope"]+=1
            continue
        screens["m1"]+=1
        if row["Market"]!="NASDAQ":
            counts["other_or_unknown_venue"]+=1
            continue
        matches=by_symbol[row["IssueSymbol"]]
        if len(matches)!=1 or matches[0]["venue"]!="XNAS":
            counts["no_unique_venue_listing"]+=1
            continue
        match=matches[0]
        cik=match["issuer_id"]
        if (not isinstance(cik,str) or not re.fullmatch(r"sec:cik:[0-9]{10}",cik)
                or cik.endswith(":0000000000") or issuer_count[cik]!=1):
            counts["no_unique_issuer"]+=1
            continue
        if not _issuer(match,row["IssueName"]):
            counts["unconfirmed_issuer_or_class"]+=1
            continue
        records.append(dict(country="US",symbol=match["symbol"],venue=match["venue"],kind=match["kind"],
                            issuer_id=cik,category="corporate_action_halt",published_date=pub.date().isoformat(),
                            published_utc=None,available_utc=seen_utc,age_calendar_days=age,
                            effective_date=effective.isoformat(),
                            quote_schedule_listed=bool(row["ResumptionDate"] and row["ResumptionQuoteTime"]),
                            trading_schedule_listed=bool(row["ResumptionDate"] and row["ResumptionTradeTime"]),
                            resumption_confirmed=None,current_halt_status=None))
    if sum(counts.values())+len(records)!=len(nodes):
        raise ValueError("denominator mismatch")
    return dict(items=len(nodes),accepted=len(records),counts=dict(counts),records=records,
                latest_date=max((record["published_date"] for record in records),default=None),
                within_screen=chronology["within_screen"],corporate_actions_screened=screens["m1"])
