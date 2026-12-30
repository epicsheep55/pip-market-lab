"""Independent local receipt reader. No command, simulation or provider is run by this check."""
import argparse
import ast
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy

HERE=Path(__file__).resolve().parent
PULSE=HERE.parents[1]
LAB=PULSE.parent
OP=PULSE/"operator"
INITIAL=OP/"HistoryVerified.json"
PAIRED=OP/"PairedBatch.json"
HISTORY_PIN="8aef27e9d52dc90a02e524973afbf114febd87ac48b9b3c31a1f820d04d4e900"
PAIRED_PIN="29b818b3a3a61055baf101dc17b9053547070087121e10443326a136d43983ae"
BATCH_PIN="0cf3b71de4dcf24909f10aea78998b0a2cddd2d9de2d767d4defd099a5e80ae5"
BASE={"stocks":"ideas","crypto":"robustness","property":"costs","combined":"challenge"}
KNOWN={**BASE,"spot":"execution"}
TEAMS=set(KNOWN.values())|{"opportunity","validation","visual","routing","dataset","evidence50"}
DENY={"wallet","runtime","secrets","private","credentials","mainnet","account","logs"}
PUBLIC=("controls/clocks.py","controls/tamper.py","critic/endpoints.py","critic/spot.py","ledgers.py","tests.py")


def need(ok,why):
    if not ok:
        raise ValueError(why)


def unique(pairs):
    result={}
    for k,v in pairs:
        need(k not in result,"duplicate object key")
        result[k]=v
    return result


def reject(_):
    raise ValueError("nonfinite numeric value")


def canonical(obj):
    return json.dumps(obj,separators=(",",":"),sort_keys=True,ensure_ascii=True,allow_nan=False).encode("ascii")


def parse(raw):
    data=json.loads(raw.decode("utf8"),object_pairs_hook=unique,parse_constant=reject)
    need(type(data) is dict,"object required")
    canonical(data)
    return data


def digest(raw):
    return sha256(raw).hexdigest()


def owned(name):
    need(name in PUBLIC,"unexpected verifier")
    location=HERE/name
    need(location.resolve()==location,"unexpected verification path")
    return runpy.run_path(str(location))


def allowed_file(path,root):
    need(path.is_absolute() and path.is_relative_to(root) and ".." not in path.parts,
         "unexpected path")
    need(path.resolve()==path and path.is_file(),"unavailable or aliased file")
    return path


def operator_file(spec,suffix):
    p=Path(spec)
    if not p.is_absolute():
        p=(OP if len(p.parts)==1 else LAB)/p
    need(p.suffix==suffix and p.is_relative_to(OP),"unexpected operator path")
    parts=p.relative_to(OP).parts
    need(all(re.fullmatch(r"[a-zA-Z0-9_-]+",name) and name.lower() not in DENY
             for name in (*parts[:-1],p.stem)),"invalid operator file")
    return allowed_file(p,OP)


def validate_extra(entries):
    out={}
    for spec in entries:
        name,eq,folder=spec.partition("=")
        need(eq and re.fullmatch(r"[a-z][a-z0-9_-]{0,62}",name) and name not in KNOWN and name not in out,
             "unexpected sub-study name")
        parts=folder.split("/")
        need(parts[0] in TEAMS and len(parts)>=2 and
             all(re.fullmatch(r"[a-zA-Z0-9_-]{1,64}",p) and p.lower() not in DENY for p in parts),
             "unexpected sub-study folder")
        need(folder.casefold() not in {f.casefold() for f in out.values()},"duplicate folder")
        out[name]=folder
    return out


def boundary(obj):
    need(obj.get("research_only") is True and type(obj.get("orders")) is int
         and obj["orders"]==0,"research or order flags")
    for k in ("authorized","trade_permission","live_authority"):
        need(obj.get(k,False) is False,"contradictory authority")
    if "actual_orders" in obj:
        need(type(obj["actual_orders"]) is int and obj["actual_orders"]==0,"conflicting order count")


def registered(code,expected):
    # Inspect only literal mappings, never evaluate or import the controller.
    tree=ast.parse(code.decode("utf-8-sig"))
    for node in tree.body:
        if (isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="GROUPS" for t in node.targets)
                and isinstance(node.value,ast.Dict)):
            for a,b in zip(node.value.keys,node.value.values):
                if (isinstance(a,ast.Constant) and isinstance(b,ast.Constant) and
                        type(a.value) is str and type(b.value) is str and a.value in expected):
                    need(expected[a.value]==b.value,"controller declares another folder")


def membership(receipt,extra,original):
    boundary(receipt)
    need(type(receipt.get("jobs")) is list and all(type(row) is dict for row in receipt["jobs"]),
         "missing job list")
    need(type(receipt.get("python")) is str and re.fullmatch(r"3\.12\.[0-9]+",receipt["python"]),
         "unexpected interpreter")
    suite=receipt.get("suite")
    need(type(suite) is str and re.fullmatch(r"[a-zA-Z0-9_-]+",suite),"suite name")
    if original:
        need(receipt.get("study")=="Pip concurrent local simulations" and
             suite in ("history","full") and not extra,"original suite changed")
    jobs=receipt["jobs"]
    names=[j.get("name") for j in jobs]
    need(all(type(n) is str for n in names),"unexpected job key")
    must_spot=suite=="full" or (suite!="history" and "spot" in names)
    if not extra:
        need(suite in ("history","full"),"unregistered study")
    expected={**(KNOWN if must_spot else BASE),**extra}
    need(len(names)==len(expected) and set(names)==set(expected),"missing or duplicate study")
    for item in jobs:
        name=item["name"]
        need(item.get("folder")==expected[name],"unexpected study folder")
        need(item.get("reference_equal") is True,"unverified model")
        boundary(item)
    return expected


def match(row,code,raw):
    data=parse(raw)
    boundary(data)
    need(len(data)>=4,"incomplete report")
    checks={"code_sha256":digest(code),"reference_sha256":digest(raw),
            "normalized_result_sha256":digest(canonical(data))}
    need(all(row.get(k)==v for k,v in checks.items()),"simulation or report hash mismatch")
    return data,checks


def baseline(jobs):
    # A new controller can add explicitly named studies, never replace historical versions.
    fixed={}
    for p,pin,names in [(INITIAL,HISTORY_PIN,BASE),(PAIRED,PAIRED_PIN,{"spot"})]:
        if not set(names).intersection(jobs):
            continue
        raw=allowed_file(p,OP).read_bytes()
        need(digest(raw)==pin,"retained run changed")
        for item in parse(raw)["jobs"]:
            if item["name"] in names:
                fixed[item["name"]]=item
    return fixed


def audit(receipt=INITIAL,operator=OP/"batch.py",extras=()):
    path=operator_file(receipt,".json")
    program=operator_file(operator,".py")
    raw=path.read_bytes()
    r=parse(raw)
    if path==INITIAL:
        need(digest(raw)==HISTORY_PIN,"original receipt changed")
    if path==PAIRED:
        need(digest(raw)==PAIRED_PIN,"paired receipt changed")
    source=program.read_bytes()
    original=program==OP/"batch.py"
    if original:
        need(digest(source)==BATCH_PIN==digest((HERE/"BatchSource.txt").read_bytes()),"registered controller changed")
    need(digest(source)==r["operator_sha256"],"controller receipt mismatch")
    expected=membership(r,validate_extra(extras),original)
    pinned=baseline(expected)
    registered(source,expected)
    times=owned("controls/clocks.py")["proof"](r)
    begin=max(j["began_ns"] for j in r["jobs"])
    finish=min(j["finished_ns"] for j in r["jobs"])
    need(finish-begin==times["common_ns"] and times["swept_common_ns"]==max(0,finish-begin),
         "interval intersection")
    need(bool(finish>begin)==(times["peak"]==len(expected)),"process overlap disagreement")
    human=owned("critic/endpoints.py")["proof"]
    accounting=owned("ledgers.py")["proof"]
    results={}
    for row in r["jobs"]:
        name=row["name"]
        folder=PULSE/expected[name]
        script=allowed_file(folder/"simulate.py",PULSE)
        frozen=allowed_file(folder/"Result.json",PULSE)
        data,hashes=match(row,script.read_bytes(),frozen.read_bytes())
        if name in KNOWN:
            need(all(pinned[name].get(k)==v for k,v in hashes.items()),"historical comparison drift")
        if name in BASE:
            check=human(name,data)
            detail=accounting(name,data)
            need(detail["terminal_rows"]==check["reported"],"terminal reconciliation")
        elif name=="spot":
            check=owned("critic/spot.py")["proof"](data)
            detail={"scope":"Displayed book scenarios. Actual fills unavailable."}
        else:
            check=dict(status="report_hashes_only",rows=None,reported=None,withheld=None,additive=False,
                       limitation="No study-specific economic schema registered. Terminal outcomes unreviewed.")
            detail=None
        results[name]=dict(folder=expected[name],sha256=hashes,terminal=check,ledger=detail)
    core=[results[n]["terminal"] for n in BASE]
    return dict(receipt=path.relative_to(LAB).as_posix(),receipt_sha256=digest(raw),
                operator=program.relative_to(LAB).as_posix(),operator_sha256=digest(source),
                suite=r["suite"],research_only=True,orders=0,
                clocks=times,common_begin_ns=begin,common_finish_ns=finish,
                all_elapsed_intervals_overlap=finish>begin,
                historical_cases=sum(q["rows"] for q in core),
                historical_reportable=sum(q["reported"] for q in core),
                historical_no_endpoint=sum(q["withheld"] for q in core),
                no_combined_account=True,jobs=results,
                limits=["Report hashes match current retained bytes. Worker stdout was not preserved separately.",
                        "No independent OS attestation, provider access, market replay or CPU overlap measurement.",
                        "Overlapping simulated alternatives are not a jointly funded portfolio."])


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument("receipt",nargs="?",default=INITIAL)
    cli.add_argument("--operator",default=OP/"batch.py")
    cli.add_argument("--extra",action="append",default=[])
    args=cli.parse_args()
    answer=audit(args.receipt,args.operator,args.extra)
    if answer["receipt_sha256"]==HISTORY_PIN:
        need(canonical(answer)==(HERE/"History.json").read_bytes(),"baseline proof changed")
        tests=owned("tests.py")["proof"]()
        need(canonical(tests)==(HERE/"Tests.json").read_bytes(),"control results changed")
    if answer["receipt_sha256"]==PAIRED_PIN:
        need(canonical(answer)==(HERE/"Paired.json").read_bytes(),"paired proof changed")
        tests=owned("tests.py")["spot"]()
        need(canonical(tests)==(HERE/"SpotTests.json").read_bytes(),"spot controls changed")
    print(canonical(answer).decode("ascii"))


if __name__=="__main__":
    main()
