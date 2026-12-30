"""One explicitly invoked, bounded pass. No account, polling service or order endpoint."""
import http.client
import json
from pathlib import Path
import sys
from email.utils import parsedate_to_datetime, format_datetime
from decimal import Decimal
import hashlib
import time
import re
import urllib.parse
import uuid

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
CLOCK=ROOT/"router_clock"
sys.path.insert(0,str(HERE))
from screen import require, Reject, screen

HOST="api-v3.raydium.io"
ROUTE="/pools/info/list-v2"
BASE=(("size","1000"),("sortField","liquidity"),("sortType","desc"))
PIN211="582ea55b23b35fcb8b1abdeecdfc980d771081c6a700f6932b0d270184acc7d2"
MAX=12_000_000
LIMIT=20_000
MAXTIME=56_000
MINWAIT=3_000
FILES=("Plan.md","Timing.md","screen.py","visit.py","tests.py","docs/README.md","docs/Verified.json")
REPORT="Snapshot.json"
START="Claim.json"
TERMS="https://docs.raydium.io/resources/license"
ORIGIN="https://docs.raydium.io/api-reference/api-v3-endpoints/pools/list-pools-with-advanced-filters-v2"

def enc(x):
    return (json.dumps(x,sort_keys=True,ensure_ascii=True,separators=(",",":"),allow_nan=False)+"\n").encode("ascii")

def digest(b):
    return hashlib.sha256(b).hexdigest()

def now():
    return time.time_ns()//1_000_000

def material(path):
    require(path.resolve()==path and path.is_file() and path.is_relative_to(ROOT),"source")
    return path.read_bytes()

def create(name,value):
    p=HERE/name
    require(p.resolve()==p and p.parent==HERE,"location")
    raw=enc(value)
    with p.open("xb") as f:
        f.write(raw)
    require(material(p)==raw,"changed")
    return digest(raw)

def seconds():
    return time.perf_counter_ns()//1_000_000

def untrusted(blob):
    def keys(items):
        result=dict(items)
        require(len(result)==len(items),"duplicate_key")
        return result
    def real(s):
        require(len(s)<=72,"number")
        d=Decimal(s)
        require(d.is_finite() and abs(d.as_tuple().exponent)<=90,"number")
        return d
    def invalid(s):
        raise Reject("nonfinite")
    def integer(s):
        require(len(s)<=72,"number")
        return int(s)
    try:
        return json.loads(blob.decode("utf8"),object_pairs_hook=keys,parse_int=integer,
                          parse_float=real,parse_constant=invalid)
    except Reject:
        raise
    except (ValueError, ArithmeticError, UnicodeError, RecursionError):
        raise Reject("malformed") from None

def cursor_token(v):
    return type(v) is str and bool(re.fullmatch(r"[!-~]{1,512}",v))

def location(cursor):
    require(cursor is None or cursor_token(cursor),"cursor")
    values=BASE if cursor is None else BASE+(("nextPageId",cursor),)
    path=ROUTE+"?"+urllib.parse.urlencode(values,quote_via=urllib.parse.quote)
    require(len(path)<=1800 and urllib.parse.parse_qsl(path.split("?",1)[1])==list(values),"encoding")
    return path

def parse(blob,observed_ms,prior_cursor=None):
    require(type(blob) is bytes and 0<len(blob)<=MAX and type(observed_ms) is int,"body")
    obj=untrusted(blob)
    require(type(obj) is dict and obj.get("success") is True and
            obj.get("msg") in (None,"") and obj.get("error") in (None,""),"envelope")
    rid=obj.get("id")
    require(type(rid) is str and bool(re.fullmatch(
        r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}",rid))
        and uuid.UUID(rid).int!=0,"request_id")
    entry=obj.get("data")
    require(type(entry) is dict and type(entry.get("data")) is list
            and 1<=len(entry["data"])<=1000,"page")
    cur=entry.get("nextPageId")
    if cur is None or cur=="":
        cur=None
    else:
        require(cursor_token(cur) and cur!=prior_cursor,"cursor")
    if "hasNextPage" in entry:
        require(entry["hasNextPage"] is (cur is not None),"pagination")
    return rid.lower(),entry["data"],cur

def date_ms(date_headers,age_headers,sent_ms,received_ms):
    require(type(sent_ms) is int and type(received_ms) is int
            and 0<=received_ms-sent_ms<=LIMIT,"time")
    require(len(date_headers)==1 and len(age_headers)<=1,"headers")
    value=date_headers[0]
    require(type(value) is str and len(value)==29,"date")
    try:
        dt=parsedate_to_datetime(value)
        require(format_datetime(dt,usegmt=True)==value,"date")
        origin=int(dt.timestamp())*1000
    except Reject:
        raise
    except (TypeError,ValueError,OverflowError,OSError):
        raise Reject("date") from None
    age=age_headers[0] if age_headers else "0"
    require(type(age) is str and re.fullmatch(r"(?:0|[1-9][0-9]?)",age)
            and int(age)<=90,"age")
    require(origin<=sent_ms+5000,"future")
    # RFC 9111 section 4.2.3. The apparent age at receipt competes with
    # the upstream age plus transport delay, without adding them twice.
    effective=min(origin,sent_ms-1000*int(age))
    require(received_ms-effective<=120_000,"stale")
    return effective

def pinned():
    return {name:digest(material(HERE/name)) for name in FILES}

def lock(pin):
    body=material(HERE/"Freeze.json")
    require(digest(body)==pin,"wrong_pin")
    obj=untrusted(body)
    require(body==enc(obj) and obj["inputs"]==pinned(),"changed_source")
    require(obj["freeze_ms"]<=now() and obj["clock"]==PIN211,"freeze")
    for k,d in obj["review"].items():
        require(re.fullmatch(r"independent/[A-Za-z0-9_.-]+",k) and
                digest(material(HERE/k))==d,"review")
    return pin

def interlock():
    require(digest(material(CLOCK/"Seal.json"))==PIN211,"clock_seal")
    for i in range(22):
        start=CLOCK/f"Start-{i:02d}.json"
        receipt=CLOCK/f"Visit-{i:02d}.json"
        if not start.exists() and not receipt.exists():
            continue
        require(start.is_file() and receipt.is_file(),"clock_busy")
        initial=material(start)
        claimed=untrusted(initial)
        visit=untrusted(material(receipt))
        require(claimed["pin"]==PIN211 and claimed["index"]==i and
                visit["marker"]==digest(initial) and visit["index"]==i,"clock_id")
        require(visit["halted"] is False and
                not any(str(v.get("status","")).startswith("denied") for v in visit["quotes"].values()),
                "clock_denied")

def window(t):
    # One extra minute ahead of the separate hour-quarter study allows a bounded pass to finish.
    require(not 9<=(t//60_000)%60<=22,"clock_window")

def fetch(cursor):
    """Single TLS GET, no redirects, credentials, environment proxies or exception details."""
    con=http.client.HTTPSConnection(HOST,timeout=8)
    try:
        con.request("GET",location(cursor),headers={"Accept":"application/json","Accept-Encoding":"identity"})
        response=con.getresponse()
        require(response.status not in {401,402,403,407,418,429,451},"restricted")
        require(response.status==200,"http")
        headers=response.headers
        for k in ("WWW-Authenticate","Location","Retry-After","Proxy-Authenticate"):
            require(not headers.get_all(k,[]),"restricted")
        require(len(headers.get_all("Content-Type",[]))==1 and
                headers.get_content_type()=="application/json","content_type")
        require(headers.get_all("Content-Encoding",[]) in ([],["identity"]),"encoding")
        transfer=headers.get_all("Transfer-Encoding",[])
        require(transfer in ([],["chunked"]),"transfer")
        length=headers.get_all("Content-Length",[])
        if length:
            require(not transfer and len(length)==1 and re.fullmatch("[1-9][0-9]{0,7}",length[0])
                    and int(length[0])<=MAX,"size")
        # A small timeout on individual reads and an absolute monotonic budget.
        pieces=[]
        n=0
        cutoff=seconds()+10_000
        while n<=MAX and seconds()<=cutoff:
            b=response.read1(min(MAX+1-n,65536))
            if not b:
                break
            pieces.append(b)
            n+=len(b)
        else:
            raise Reject("bounded_read")
        require(0<n<=MAX and (not length or n==int(length[0])),"size")
        return b"".join(pieces),headers.get_all("Date",[]),headers.get_all("Age",[])
    finally:
        con.close()

def one_pass(log,read,guard,epoch,clock,pause):
    ids=set()
    cursor=None
    rows=[]
    start=epoch()
    monotonic=clock()
    prior_end=None
    for i in range(2):
        if i:
            if cursor is None:
                break
            elapsed=clock()-prior_end
            require(elapsed>=0,"clock")
            if elapsed<MINWAIT:
                pause((MINWAIT+40-elapsed)/1000)
        guard()
        sent=epoch()
        window(sent)
        before=clock()
        require(0<=before-monotonic<MAXTIME-LIMIT,"budget")
        if i:
            require(sent-log["pages"][-1]["received_ms"]>=MINWAIT and
                    before-prior_end>=MINWAIT,"spacing")
        log["attempts"]+=1
        blob,dates,ages=read(cursor)
        received=epoch()
        prior_end=clock()
        require(0<=prior_end-before<=LIMIT and abs((prior_end-before)-(received-sent))<=1000,"duration")
        origin=date_ms(dates,ages,sent,received)
        rid,page,new_cursor=parse(blob,received,cursor)
        require(rid not in ids,"repeated_request_id")
        ids.add(rid)
        inspected=screen(page,received)
        log["pages"].append(dict(page=i+1,bytes=len(blob),body_sha256=digest(blob),sent_ms=sent,
                 received_ms=received,transport_ms=prior_end-before,effective_ms=origin,rows=len(page),
                 available_next=new_cursor is not None,forms=inspected["supported_layouts"]))
        require(sum(inspected["supported_layouts"].values())>0,"unrecognized_rows")
        cursor=new_cursor
        rows.extend(page)
    stop=epoch()
    guard()
    require(0<=stop-start<=MAXTIME and abs((clock()-monotonic)-(stop-start))<=1000,"budget")
    oldest=max(stop-r["effective_ms"] for r in log["pages"])
    require(oldest<=120_000,"stale_combined")
    out=screen(rows,stop)
    require(sum(out["supported_layouts"].values())>0,"no_distinct_pools")
    done=epoch()
    require(done>=stop and done-start<=MAXTIME and clock()-monotonic<=MAXTIME and
            oldest+done-stop<=120000,"final_age")
    out.update(status="two_pages" if len(log["pages"])==2 else "one_page_only",
               assessed_ms=stop,complete_ms=done,total_ms=done-start,
               oldest_transport_ms=max(0,oldest+done-stop),more_available=cursor is not None)
    return out

def produce(log,read,guard,epoch,clock,pause):
    try:
        return {**one_pass(log,read,guard,epoch,clock,pause),**log}
    except Reject as e:
        code=str(e)
        if not re.fullmatch("[a-z_]{1,32}",code):
            code="invalid"
    except (OSError,http.client.HTTPException):
        code="transport"
    except Exception:
        code="invalid"
    return {**log,"status":"stopped","reason":code,"rows":None,"unique_bases":None,
            "shortlist":[],"eligible_to_trade":False,"approved":0}

def release(pin,clear):
    require(clear=="--public-clear","clearance")
    lock(pin)
    interlock()
    window(now())
    require(not any((HERE/n).exists() for n in (START,REPORT)),"already_claimed")
    marker=create(START,dict(pin=pin,claimed_ms=now()))
    log=dict(attempts=0,pages=[],experiment="PIP-237",attribution="Raydium API v3",
             service_terms=TERMS,documentation=ORIGIN,research_only=True,private=True,
             row_time_verified=False,source_sha256=pin,claim_sha256=marker)
    result=produce(log,fetch,interlock,now,seconds,time.sleep)
    lock(pin)
    saved=create(REPORT,result)
    print("snapshot",saved,result["status"],result.get("reason",""),result["attempts"],
          result["rows"],result["unique_bases"],len(result["shortlist"]))

def verify(pin,snapshot):
    lock(pin)
    mark=material(HERE/START)
    raw=material(HERE/REPORT)
    data=untrusted(raw)
    require(digest(raw)==snapshot and enc(data)==raw and data["claim_sha256"]==digest(mark)
            and untrusted(mark)["pin"]==pin==data["source_sha256"],"digest")
    require(data["approved"]==0 and data["eligible_to_trade"] is False and data["row_time_verified"] is False
            and data["research_only"] is True and 0<=data["attempts"]<=2,"authority")
    if data["status"]=="stopped":
        require(data["rows"] is None and data["unique_bases"] is None and data["shortlist"]==[],"stop")
    else:
        n=len(data["pages"])
        require(n in (1,2) and n==data["attempts"] and data["status"]==("one_page_only" if n==1 else "two_pages"),"status")
        require(data["rows"]==sum(r["rows"] for r in data["pages"])
                ==sum(data["excluded"].values())+data["eligible_pools"],"rows")
        require(data["eligible_pools"]==data["unique_bases"]+data["other_pools_for_same_base"]
                and data["unique_bases"]==sum(data["quotes"].values()),"coverage")
        require(len(data["shortlist"])==len({r["mint"] for r in data["shortlist"]})
                ==min(data["unique_bases"],20),"shortlist")
        require(not ({r["pool"] for r in data["shortlist"]} &
                     {r["mint"] for r in data["shortlist"]}),"cross_role")
    print("verified_summary",data["status"],data["attempts"],data["rows"],data["unique_bases"])

def main(args):
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2]==(3,12) and __debug__,"python")
    if len(args)==3 and args[0]=="collect":
        release(*args[1:])
    elif len(args)==3 and args[0]=="verify":
        verify(*args[1:])
    elif len(args)==2 and args[0]=="status":
        lock(args[1])
        interlock()
        print("offline_status", "claimed" if (HERE/START).exists() else "unused",
              "receipt" if (HERE/REPORT).exists() else "no_receipt",
              "reserved" if 9<=now()//60_000%60<=22 else "unreserved")
    else:
        raise Reject("usage")
if __name__=="__main__":
    try:
        main(sys.argv[1:])
    except Exception as error:
        print("stopped",str(error) if isinstance(error,Reject) else "local_integrity")
        sys.exit(1)
