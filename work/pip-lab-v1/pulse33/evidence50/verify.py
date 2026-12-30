"""Offline workbook. No collection, browser, scheduled action or filesystem writes."""
from datetime import UTC,datetime,timedelta
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE=Path(__file__).resolve().parent
FROZEN="c6bdab8bd77e28f9e1bebb75dc6cd146fbd92e748f09a43e5d62654a7bf55be2"
RESULT="554667b70e804a529269b7e510d6d18084d0ae3dd0f3047522a183e0bc3ac083"


def need(check):
    if not check:
        raise ValueError("unexpected evidence or timing behavior")


def digest(file):
    return sha256((HERE/file).read_bytes()).hexdigest()


def module(file):
    return runpy.run_path(str(HERE/file))


def fictional(manual):
    receipt=manual["replay"]()
    moment=max(datetime.fromisoformat(receipt["feeds"][key]["seen_utc"]) for key in ("fed","halts"))
    checks=0
    for sec in (-1,0,59,60,61):
        at=(moment+timedelta(seconds=sec)).isoformat().replace("+00:00","Z")
        try:
            manual["_check"](receipt,at)
        except ValueError:
            need(sec<60)
        else:
            need(sec>=60)
        checks+=1
    for key in ("fed","halts"):
        original=manual["replay"]()
        original["feeds"][key]["status"]="unavailable"
        try:
            manual["_check"](original,(moment+timedelta(minutes=10)).isoformat())
        except ValueError:
            checks+=1
        else:
            raise ValueError("earlier failure was ignored")
    c=manual["COLLECTOR"]
    cases=[]
    for mode in ("refused","malformed","minimal","empty"):
        calls=[]
        saved={}
        def fake(url,allow):
            need(url in (c["FED"],c["HALTS"]) and allow==[url] and url not in calls)
            calls.append(url)
            seen="2026-12-30T17:00:00Z"
            proof=dict(url=url,seen_utc=seen,requested_utc=seen,requests=1,raw_retained=False,
                       http=200,status="received")
            if mode=="refused" and url==c["FED"]:
                return dict(proof,http=403,status="unavailable"),None
            if mode=="malformed" and url==c["HALTS"]:
                return proof,b"<!DOCTYPE rss><rss><channel/></rss>"
            if mode=="minimal" and url==c["FED"]:
                return proof,(b"<rss><channel><item><title>Fictional minutes</title>"
                    b"<link>https://www.federalreserve.gov/newsevents/pressreleases/fake.htm</link>"
                    b"<pubDate>2026-12-30</pubDate></item></channel></rss>")
            return proof,b"<rss><channel/></rss>"
        f=manual["_batch"](fake,saved.__setitem__)
        need(calls==[c["FED"],c["HALTS"]] and f["feeds"]==saved and f["orders"]==0)
        need(saved["boi"]["items"] is None and saved["boi"]["requests"]==0)
        need(saved["fed"]["items"]==({"refused":None,"minimal":1}.get(mode,0)))
        need(saved["halts"]["items"]==(None if mode=="malformed" else 0))
        if mode=="minimal":
            item=saved["fed"]["records"][0]
            need(item["published_utc"] is None and item["listings"]==[] and
                 item["policy_outcome_confirmed"] is None and item["topic"]=="minutes")
        checks+=1
        cases.append(mode)
    return dict(checks=checks,synthetic=True,modes=cases,requests_to_public_sources=0)


def build():
    need(digest("Freeze.json")==FROZEN and digest("Result.json")==RESULT)
    files=json.loads((HERE/"Freeze.json").read_bytes())
    need(all(digest(k)==v for k,v in files.items()))
    manual=module("manual.py")
    collector=manual["COLLECTOR"]
    observed=manual["replay"]()
    need(observed["research_only"] is True and observed["orders"]==0 and
         observed["trade_permission"] is False and observed["evidence_credit"]==0)
    need(observed["feeds"]["boi"]==collector["boi_gap"]())
    central=module("controls/central.py")
    other=module("controls/challenge.py")["proof"](central["parse"],collector["filter_items"])
    critic=module("critic/challenge.py")["proof"](module("halts.py")["parse"])
    need(not critic["failures"] and critic["checks"]==critic["passed"]==30)
    comparison=module("critic/reconcile.py")["proof"]()
    source_pins={key:digest(key) for key in ("first/boi.json","first/fed.json","first/halts.json",
               "manual.py","critic/reconcile.py","Owners.json","verify.py")}
    return dict(result_sha256=RESULT,freeze_sha256=FROZEN,extra_files=source_pins,
                central=central["proof"](),date_cases=other,identity_cases=critic,
                synthetic_transport=fictional(manual),independent_review=comparison)


def verify():
    proof=build()
    if module("collector.py")["wire"](proof)!=(HERE/"Verification.json").read_bytes():
        raise ValueError("retained receipt changed")
    return dict(result=RESULT,verification=digest("Verification.json"),
                offline=True,orders=0)


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
