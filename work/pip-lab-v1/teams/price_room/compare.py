"""Crosswalk of separately sealed original and independently recomputed evidence."""
from collections import Counter
from pathlib import Path
from datetime import datetime, UTC
import csv
import sys

ROOT=Path(__file__).resolve().parent
OTHER=ROOT/"crosscheck"
sys.path.insert(0,str(ROOT))
from evidence import digest,read,require,emit,json_data,verify_inputs


def verify_receipts():
    verify_inputs()
    for folder in (ROOT,OTHER):
        for source in ("Code.json","Receipt.json"):
            for p,want in read(folder/source)["sha256"].items():
                require(digest(folder/p)==want,"receipt "+p)
    return {p:digest(ROOT/p) for p in ("Receipt.json","crosscheck/Receipt.json","compare.py")}


def load_csv(p):
    def value(name,v):
        if v=="":
            return None
        if name.endswith("_hex") or name in {"key","symbol","reason"}:
            return v
        return int(v)
    with p.open(newline="") as f:
        return [{k:value(k,v) for k,v in r.items()} for r in csv.DictReader(f)]


def compare(left,right,tag):
    require(type(left) is type(right),tag+" type")
    if isinstance(left,dict):
        require(left.keys()==right.keys(),tag+" fields")
        return sum(compare(v,right[k],tag+"."+k) for k,v in left.items())
    if isinstance(left,list):
        require(len(left)==len(right),tag+" row count")
        return sum(compare(v,w,tag+f".{i}") for i,(v,w) in enumerate(zip(left,right,strict=True)))
    require(left==right,tag+f" mismatch {left!r} versus {right!r}")
    return 1


def coverage():
    result={}
    status={"ELIGIBLE":"eligible","SHORT":"too few","UNRESOLVED":"incomplete"}
    for key,r in read(ROOT/"Coverage.json").items():
        result[key]={k:r[k] for k in ("canceled","closed","prefix","scheduled","start")}
        result[key].update(status=status[r["status"]],source=r["source_status"],end=r["end_exclusive"],
                           first_gap=r["gaps"][0]["decision"] if r["gaps"] else None,unknown=r["unresolved"])
    return result


def sales():
    out=[]
    for r in load_csv(ROOT/"Sales.csv"):
        obj={k:r[k] for k in ("key","decision","symbol","entry","sale","reason")}
        obj.update(stake=r["principal"],entry_open=r["entry_hex"],sale_open=r["sale_open_hex"],ratio=r["ratio_hex"])
        obj.update({f"b{b}":r[f"base_{b}"] for b in (0,10,20,50)})
        out.append(obj)
    return out


def proof_rows():
    def sign(obj):
        failure=0 if obj["cap"] is None else obj["cap"]+1
        v=obj["at_zero"] if obj["cap"] is None else obj["at_next"]
        return dict(pass_margin=obj["at_cap"],fail_margin=v,failed_fee=failure)
    def budget(obj):
        return dict(failed_fee=obj["first_failed_fee"],first_block=obj["first_block"]["decision"],
                    first_block_cash=obj["first_block"]["cash"])
    result=[]
    for row in read(ROOT/"Boundaries.json"):
        original,trim=row["original"],row["trim"]
        result.append(dict(key=row["key"],bp=row["bp"],best_decision=row["removed_decision"],
                 cap=sign(original["cash"]),joint_cap=sign(original["cash_and_sol"]),budget=budget(original["funding"]),
                 trim_n=trim["n"],trim_cap=sign(trim["cash"]),trim_joint_cap=sign(trim["cash_and_sol"]),
                 trim_budget=budget(trim["funding"]),trim_budget_cap=trim["funding"]["cap"]))
    return result


def align(items,fields):
    return [{k:v for k,v in d.items() if k in fields} for d in items]


def challenge_checker():
    probes=[(1,True),(0,None),(None,0),({"net":0},{"net":1}),({"cash":7},{}),([1,2],[2,1]),([1],[1,1])]
    rejected=0
    for a,b in probes:
        try:
            compare(a,b,"synthetic")
        except ValueError:
            rejected+=1
    require(rejected==len(probes),"mutation checks")
    return rejected


def main():
    files=verify_receipts()
    seal=ROOT/"ComparisonSeal.json"
    if sys.argv[1:]==["seal"] and not seal.exists():
        emit(seal.name,json_data(dict(utc=datetime.now(UTC).isoformat(),sha256=files)))
    require(files==read(seal)["sha256"],"reconciliation seal")
    if sys.argv[1:]==["seal"]:
        return
    require(sys.argv[1:]==["run"],"seal or run")
    mandatory_grid="key bp f n base net sol best trim_n trim_net wins losses flat debits credits funded_cash trim_funded_cash first_block first_block_cash".split()
    mandatory_joint="pair bp cap trim_cap joint_cap trim_joint_cap budget_cap trim_budget_cap funded_joint_cap trim_funded_joint_cap".split()
    sources={"Coverage":coverage(),"Sales":sales(),"Envelope":read(ROOT/"Envelope.json"),"Boundaries":proof_rows(),
             "Grid":align(load_csv(ROOT/"Grid.csv"),mandatory_grid),"Joint":align(read(ROOT/"Joint.json"),mandatory_joint)}
    require((ROOT/"Envelope.json").read_bytes()==(OTHER/"Envelope.json").read_bytes(),"fee envelope not byte-identical")
    counts={}
    for table,source in sources.items():
        reviewed=read(OTHER/(table+".json"))
        if isinstance(source,list):
            identity={"Sales":["key","decision"],"Joint":["pair","bp"],"Grid":["key","bp","f"]}.get(table,["key","bp"])
            def order(r):
                return tuple(r[k] for k in identity)
            for data in (source,reviewed):
                require(len({order(t) for t in data})==len(data),table+" unique identities")
                data.sort(key=order)
        counts[table]=dict(rows=len(source),scalars=compare(source,reviewed,table))
    receipt=dict(checks=counts,scalars=sum(v["scalars"] for v in counts.values()),rejected=challenge_checker(),
                 envelope_digest=digest(ROOT/"Envelope.json"),seal=digest(seal),mismatches=0)
    emit("Agreement.json",json_data(receipt))
    print(json_data(receipt).decode())


if __name__=="__main__":
    main()
