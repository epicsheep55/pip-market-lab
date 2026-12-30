"""One bounded research read with explicit destination. Never requested by verification."""
from collections import Counter
from datetime import date,datetime
from hashlib import sha256
from pathlib import Path
import json,runpy


HERE=Path(__file__).resolve().parent
HALTS="https://www.nasdaqtrader.com/rss.aspx?feed=tradehalts"
FED="https://www.federalreserve.gov/feeds/press_monetary.xml"
DIRECTORY="https://www.boi.org.il/en/communication-and-publications/press-releases/"
PAGES={"home.json":"3edfb7de0ec54a219f8de6167cbbf40ef6f3ffe17c6fa17d2460581e68bae54e",
       "index.json":"cbf9314cf8cc32a5cdab15ffaff3cc788942829e97fd5043c2ffdfcbf3b13a00"}
LIMITS={
    "halts":"Historical observations from M1 corporate actions with exact issuer and class only. Neither a listed schedule nor absence confirms resumption. Original feed text not retained.",
    "fed":"Fed monetary notices only. Topic from publication metadata. No independently confirmed policy outcome, issuer attribution or return.",
    "boi":"No qualifying RSS or Atom address in the two approved directories. No feed read. Notices unknown."
}


def wire(x):
    return (json.dumps(x,sort_keys=True,indent=2,ensure_ascii=True,allow_nan=False)+"\n").encode()


def module(name):
    return runpy.run_path(str(HERE/name))


def filter_items(parsed):
    """Separate a recent document label from a policy outcome."""
    seen=parsed["seen_utc"]
    moment=datetime.fromisoformat(seen)
    rejected=Counter(parsed["rejected"])
    if parsed["duplicates"]:
        rejected["duplicate"]+=parsed["duplicates"]
    records=[]
    for notice in parsed["items"]:
        day=date.fromisoformat(notice["published_date"])
        stamp=notice["published_utc"]
        age=(moment.date()-day).days
        if age<0 or stamp is not None and datetime.fromisoformat(stamp)>moment:
            rejected["future"]+=1
        elif age>7:
            rejected["older_than_seven_days"]+=1
        else:
            records.append(dict(notice,available_utc=seen,age_calendar_days=age,listings=[],
                                policy_outcome_confirmed=None))
    if len(records)+sum(rejected.values())!=parsed["items_seen"]:
        raise ValueError("unreconciled notice counts")
    records.sort(key=lambda x:(x["published_date"],x["url"]),reverse=True)
    return dict(items=parsed["items_seen"],accepted=len(records),counts=dict(rejected),records=records,
                latest_date=max((r["published_date"] for r in records),default=None))


def base(feed,url):
    return dict(status="unavailable",url=url,country="IL" if feed=="boi" else "US",
                seen_utc=None,items=None,accepted=None,counts={},records=[],latest_date=None,limits=LIMITS[feed])


def boi_gap():
    pages=[]
    for page,pin in PAGES.items():
        data=(HERE/"discovery"/page).read_bytes()
        receipt=json.loads(data)
        if sha256(data).hexdigest()!=pin or receipt["official_rss_links"] or receipt["http"]!=200:
            raise ValueError("unexpected directory receipt")
        pages.append(receipt)
    return dict(base("boi",None),status="unverified_feed_address",directory_url=DIRECTORY,
                directory_checked_utc=pages[-1]["seen_utc"],requests=0,
                directory_receipts=PAGES,raw_retained=False)


def observe(which,fetch):
    if which=="boi":
        return boi_gap()
    url={"halts":HALTS,"fed":FED}[which]
    receipt,body=fetch(url,[url])
    output=dict(base(which,url),**receipt)
    if body is None:
        return output
    try:
        if which=="halts":
            lib=module("halts.py")
            inventory=lib["directory"](receipt["seen_utc"])
            result=lib["parse"](body,receipt["seen_utc"],inventory)
            output.update(inventory_sha256=lib["DIRECTORY_PIN"],inventory_us=len(inventory))
        else:
            parsed=module("controls/central.py")["parse"](which,body,receipt["seen_utc"])
            result=filter_items(parsed)
        output.update(result,status="read")
    except (ValueError,TypeError,KeyError,OverflowError,OSError):
        output["status"]="unverified_payload"
    return output


def report(feeds):
    return dict(research_only=True,orders=0,feeds=feeds,age_window_calendar_days=[0,7],
                source_clocks="Publication day and UTC receipt kept separately. No availability before receipt.",
                evidence_credit=0,news_sends=0,trade_permission=False)


def collect(destination):
    """The registered observation has one exclusive path. A second read needs a separate study."""
    target=Path(destination)
    if target.resolve()!=HERE/"first" or target.is_symlink() or target.exists():
        raise ValueError("registered destination must be new")
    target.mkdir(exist_ok=False)
    fetch=module("transport.py")["fetch"]
    feeds={}
    for which in ("boi","fed","halts"):
        with (target/(which+".json")).open("xb") as receipt:
            result=observe(which,fetch)
            receipt.write(wire(result))
            feeds[which]=result
    return report(feeds)
