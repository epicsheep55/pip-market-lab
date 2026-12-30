"""Offline internal comparison. Only operator-released, sanitized market fields are used."""
import ast
from collections import Counter
import datetime as dt
from decimal import Decimal as D, Context, localcontext
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path

HERE=Path(__file__).resolve().parent
PAPER=HERE.parents[2]/"operator"/"paper"
V2=HERE.parent/"v2"
BINDING="03195727bbd1b18799046860fe6a4c5514bb26fd41a2cf0c2b5f025335d63757"
SELECTION="299545453c6ecaeaf7c8c16792bfabc91c87d2e9851aa9afd9c37ffd67b324c7"
NS=10**9
LIMITS={"entry":("17:38","17:40"),"exit":("17:53","17:55")}


def must(condition,message):
    if not condition:
        raise ValueError(message)


def pin(raw):
    return sha256(raw).hexdigest()


def digest(path):
    return pin(path.read_bytes())


def unique(pairs):
    must(len(dict(pairs))==len(pairs),"duplicate key")
    return dict(pairs)


def refused(_):
    raise ValueError("nonfinite number")


def load(path,expected=None):
    raw=path.read_bytes()
    if expected is not None:
        must(pin(raw)==expected,"source changed")
    return json.loads(raw,parse_float=D,object_pairs_hook=unique,parse_constant=refused)


def bindings():
    frozen=load(HERE/"Frozen.json",BINDING)
    for filename,expected in frozen["files"].items():
        must(digest(HERE/filename)==expected,"frozen "+filename+" changed")
    return frozen["files"]


def parser(expected):
    # Never import the reader. Select only numerical helpers and quote rules from
    # the byte-pinned original. Omit all other imports, URLs and executable code.
    src=(PAPER.parent/"iex.py").read_bytes()
    must(pin(src)==expected,"parser changed")
    defs={"count_ns","stamp","clock_check","regular_clock","value","parse_quotes"}
    constants={"SECOND","MAX_AGE","PRIMARY","TAPES","SYMBOLS","REVIEW_ONLY","STAMP"}
    selected=[]
    for item in ast.parse(src).body:
        if isinstance(item,ast.Assign) and all(isinstance(t,ast.Name) and t.id in constants for t in item.targets):
            selected.append(item)
        elif isinstance(item,ast.FunctionDef) and item.name in defs:
            selected.append(item)
        elif isinstance(item,ast.Expr) and ast.unparse(item).startswith("PRIMARY.update("):
            selected.append(item)
    env={"D":D,"re":re,"dt":dt}
    expr=ast.Module(body=selected,type_ignores=[])
    exec(compile(expr,"<pinned pure IEX quote parser>","exec"),env)
    must(defs|constants<=env.keys() and len(env["SYMBOLS"])==21,"incomplete parser")
    return env


def filtered(doc,mode,env,freeze):
    ns=env["count_ns"]
    must(type(doc) is dict and mode in LIMITS and doc.get("mode")==mode,"phase")
    must(doc.get("research_only") is True and type(doc.get("orders")) is int and doc["orders"]==0,"scope")
    must("unavailable" not in doc and doc.get("in_window") is True,"unavailable or late")
    must(doc.get("is_open") is True and doc.get("feed")=="iex" and doc.get("currency")=="USD","source")
    must(doc.get("symbols")==list(env["SYMBOLS"]),"roster")
    must("monotonic_ns" not in doc,"unexpected elapsed clock")
    must(doc.get("plan_sha256")==freeze["Plan.md"] and doc.get("reader_sha256")==freeze["reader.py"]
         and doc.get("quote_rules_sha256")==freeze["iex.py"],"binding")
    start,clock,seen,before,received=[ns(doc.get(k)) for k in
             ("started","clock_utc","clock_seen","quote_start","quote_seen")]
    lo,hi=[ns("2026-12-30T"+x+":00Z") for x in LIMITS[mode]]
    must(lo<=start<=seen<=before<=received<hi and 0<=seen-clock<=30*NS,"packet clock")
    page=doc.get("quote_page")
    must(type(page) is dict and set(page)=={"quotes"},"filtered page")
    with localcontext(Context(prec=28)):
        return env["parse_quotes"](page,received)


def schema():
    pins=bindings()
    env=parser(pins["../../../operator/iex.py"])
    freeze=dict(load(PAPER/"Frozen.json")["files"])
    freeze["iex.py"]=pins["../../../operator/iex.py"]
    entry=load(PAPER/"Entry.json",pins["../../../operator/paper/Entry.json"])
    first=filtered(entry,"entry",env,freeze)
    decision=load(PAPER/"Selection.json",SELECTION)
    must(decision["observation_sha256"]==pins["../../../operator/paper/Entry.json"] and
         decision["seen"]==first["observed_utc"] and decision["mode"]=="entry","selection binding")
    picks=decision["picks"]
    must(set(picks)=={"all","tagged"} and all(v in env["SYMBOLS"] or v is None for v in picks.values()),"selection")
    return env,freeze,entry,first,picks


def group(first,env):
    ns=env["count_ns"]
    seen=ns(first["observed_utc"])
    xnas=[r for r in first["rows"] if r["primary"]=="XNAS"]
    recent=[r for r in xnas if r["status"]=="recent IEX"]
    ages=[seen-ns(r["source_utc"]) for r in recent]
    return dict(observed_utc=first["observed_utc"],requested=first["requested"],received=first["received"],
                xnas=len(xnas),filtered=len(recent),statuses=dict(sorted(Counter(r["status"] for r in xnas).items())),
                within_30s=sum(0<=x<=30*NS for x in ages),within_10s=sum(0<=x<=10*NS for x in ages),
                within_5s=sum(0<=x<=5*NS for x in ages))


def project(doc):
    return dict(symbols=doc["symbols"],quote_seen=doc["quote_seen"],quote_page={"quotes":{
        k:{"t":v.get("t")} for k,v in doc["quote_page"]["quotes"].items() if type(v) is dict}})


def stripped(receipt):
    return {r["symbol"]:r["status"] for r in receipt["rows"] if r["primary"]=="XNAS"}


def evaluate(exit_doc):
    env,freeze,entry,first,picks=schema()
    second=filtered(exit_doc,"exit",env,freeze)
    ns=env["count_ns"]
    gap=ns(second["observed_utc"])-ns(first["observed_utc"])
    must(780*NS<=gap<=1020*NS,"paper receipt gap")
    v2=run_path(str(V2/"analyze.py"))
    report=v2["analyze"](first,second)
    must(report["monotonic_gap_ns"] is None and report["receipt_gap_ns"]==gap,"clock contradiction")
    rows=report["rows"]
    for label in (first,second):
        must(all(ns(r["source_utc"])>ns("2026-12-30T17:37:20Z") for r in label["rows"]
                 if r["status"]=="recent IEX" and ns(label["observed_utc"])-ns(r["source_utc"])<=30*NS),
             "before later registration")
    must(len(rows)==18 and all(not any((r["supported"],r["eligible"],r["tighter"])) for r in rows),
         "improper promotion")
    timing=run_path(str(HERE/"residual/check.py"))["compare"](project(entry),project(exit_doc))
    audit=run_path(str(HERE/"critic/check.py"))["audit"](first,second,report)
    return dict(entry=group(first,env),exit=group(second,env),entry_status=stripped(first),
                exit_status=stripped(second),choices=picks,unchanged_choices=len(set(picks.values())-{None}),
                comparison=report),timing,audit
