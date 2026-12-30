"""Bounded access to a single documented public resource. No retry or redirects."""
import datetime as dt
import decimal
import hashlib
import http.client
import json
import re
import threading
import time
import model

HOST = "api.coinlore.net"
ROOT = "/api/v2/tickers/"
MAX = 524288
PAGE_SIZE = 100
PAGES = 20
GAP_MS = 1500
LIMIT_MS = 58000
DELAY_MS = 8000

def ms():
    return time.time_ns() // 1_000_000

def elapsed():
    return time.monotonic_ns() // 1_000_000

class Stop(Exception):
    pass

def need(cond,why="format"):
    if not cond:
        raise Stop(why)

def digest(b):
    return hashlib.sha256(b).hexdigest()

def encode(obj):
    return (json.dumps(obj, separators=(",",":"), allow_nan=False, ensure_ascii=True, sort_keys=True)+"\n").encode("ascii")

def parse(blob):
    def unique(items):
        d = dict(items)
        need(len(d)==len(items),"duplicate_key")
        return d
    def invalid(_):
        raise Stop("not_finite")
    return json.loads(blob.decode("utf-8"), object_pairs_hook=unique, parse_float=decimal.Decimal, parse_constant=invalid)

def sync(text):
    if text is None:
        return None
    need(type(text) is str and re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:[.]\d{1,6})?(?:Z|[+]00:00)", text, re.ASCII),"sync")
    try:
        dt_utc = dt.datetime.fromisoformat(text)
        return int(dt_utc.timestamp()) * 1000 + dt_utc.microsecond // 1000
    except (ValueError,OverflowError,OSError):
        raise Stop("sync") from None

def request_path(page):
    need(type(page) is int and 0 <= page < PAGES,"page")
    return ROOT + "?start=%d&limit=100" % (page * PAGE_SIZE)

def opened(page):
    path = request_path(page)
    conn = http.client.HTTPSConnection(HOST, timeout=6)
    try:
        conn.request("GET",path,headers={
            "Accept-Encoding":"identity","Accept":"application/json",
            "User-Agent":"PipPrivateResearch/1.0 (manual market breadth study)"})
        res = conn.getresponse()
        need(res.status == 200,"http_%d" % res.status)
        for name in ("Location","WWW-Authenticate","Proxy-Authenticate","Retry-After","CF-Mitigated"):
            need(res.getheader(name) is None, "restricted")
        need(res.headers.get_content_type()=="application/json" and
            res.getheader("Content-Encoding") in (None,"identity"),"content_type")
        lengths = res.headers.get_all("Content-Length",[])
        if lengths:
            need(len(lengths)==1 and res.getheader("Transfer-Encoding") is None and
                 re.fullmatch("[0-9]{1,8}",lengths[0]) and int(lengths[0])<=MAX,"length")
        body = res.read(MAX+1)
        need(0<len(body)<=MAX and (not lengths or len(body)==int(lengths[0])),"length")
        return body
    finally:
        conn.close()

def bounded(page,budget):
    """At most one in-flight read. An overdue read ends this invocation permanently."""
    result = []
    def read():
        try:
            result.append(opened(page))
        except Stop as exc:
            result.append(str(exc))
        except Exception:
            result.append("transport")
    worker = threading.Thread(target=read,daemon=True)
    worker.start()
    worker.join(timeout=budget / 1000)
    need(not worker.is_alive() and len(result)==1,"timeout")
    if type(result[0]) is str:
        raise Stop(result[0])
    return result[0]

def decode(body,k):
    need(0<len(body)<=MAX,"size")
    val = parse(body)
    need(type(val) is dict and set(val)=={"meta","data"} and
         type(val["meta"]) is dict and type(val["data"]) is list,"payload")
    meta,data = val["meta"], val["data"]
    need({"start","limit","total","next_start","synced_at"} <= meta.keys(),"missing_metadata")
    need(not any(z.lower() in ("error","errors","warning","warnings","retry_after","retry-after",
             "limit_exceeded","restricted","captcha","auth","blocked","challenge","quota_exceeded",
             "payment_required","denied","redirect") for z in meta),"restricted")
    need(meta.get("currency","USD") in ("USD","usd",None),"currency")
    for key,n in (("start",k*100),("limit",100)):
        need(type(meta[key]) is int and meta[key]==n,"pagination")
    nxt = meta.get("next_start")
    need("next_start" in meta and len(data) <=100 and
         (nxt is None or (type(nxt) is int and nxt == (k+1)*100 and len(data)==100)),"pagination")
    count = meta.get("total")
    need(type(count) is int and count >= k*100 + len(data) and
         ((nxt is not None) == (count > k*100+len(data))),"total")
    when = sync(meta.get("synced_at"))
    rows = [model.normalize(row,k) for row in data]
    # Stop on unexpected shape instead of paging a block message disguised as data.
    need(not rows or any(r["id"] and r["price"] is not None for r in rows),"no_quotes")
    return rows,dict(start=100*k,count=len(data),next=nxt,total=count,sync=when,
                     bytes=len(body),hash=digest(body))

def available(pages,finish):
    return (len(pages)==PAGES and all(p["count"]==100 and p["sync"] is not None and
            finish-600_000 <= p["sync"] <= p["received"]+30_000 for p in pages))

def fetch():
    pages,rows = [],[]
    since = elapsed()
    begin = ms()
    halted = None
    attempted = 0
    try:
        for k in range(PAGES):
            if k:
                before = pages[-1]["received"]
                pause = max(before+1550-ms(), prev+1550-elapsed(),0)
                if pause:
                    time.sleep(pause/1000)
            sent = ms()
            need(not k or sent >= before + GAP_MS, "clock")
            budget = min(DELAY_MS,since+LIMIT_MS-elapsed())
            need(budget >= 500,"deadline")
            attempted += 1
            body = bounded(k,budget)
            received = ms()
            prev = elapsed()
            need(sent <= received <= sent + DELAY_MS and elapsed()<=since+LIMIT_MS,"deadline")
            normalized,p = decode(body,k)
            pages.append(dict(**p,sent=sent,received=received))
            rows.extend(normalized)
            if p["next"] is None:
                break
    except Stop as err:
        halted = str(err)
    except Exception:
        halted = "read_or_format"
    finish = ms()
    if not (begin <= finish <= begin + LIMIT_MS):
        halted = "clock"
    usable = not halted and available(pages,finish)
    return dict(begin=begin,finish=finish,attempted=attempted,halted=halted,pages=pages,
        rows=rows,status="complete" if usable else "unknown",screen=model.screen(rows,usable))
