"""Compare independent paths to the lead's flat files, streaming grouped transactions."""
from collections import Counter
import csv
from itertools import groupby
import json
from pathlib import Path
from reproduce import HERE,certify,sha,persist

REPORTS=HERE.parent/"results"
RAW=HERE/"Independently-replayed.jsonl"
SOURCE=HERE/"Replay-receipt.json"
KEYS=("group","window","rule","scenario","omitted")


def ours(row):
    start=row["start"]
    period=row["period"]
    group={"A":"earlier","B":"legacy"}[row["market"]]
    window={"full":"full","year":"year-"+start[:4],"month":"month-"+start,
            "half":"phase-1" if start=="2020-02" else "phase-2"}[period]
    return (group,window,row["rule"],row["scenario"],row["omitted"])


def theirs(row):
    return tuple(row[k] for k in KEYS)


def read(fp,pos):
    fp.seek(pos)
    return json.loads(fp.readline())


def csvrows(name):
    with (REPORTS/name).open(encoding="ascii",newline="") as f:yield from csv.DictReader(f)


def textvalue(val):
    return "" if val is None else str(val)


def compare(ours,theirs,key,label,metrics,disputes,exclude=()):
    for field,value in ours.items():
        if field in exclude:continue
        exp=textvalue(value)
        seen=theirs.get(field,"<MISSING FIELD>")
        metrics[label+"_fields"]+=1
        if exp!=seen:
            metrics[label+"_disagreements"]+=1
            if len(disputes)<20:disputes.append(dict(path=key,part=label,column=field,expected=exp,found=seen))
    metrics[label+"_rows"]+=1


def main():
    files=("cases.csv","passive.csv","trades.csv","renewals.csv")
    inputs={name:sha(REPORTS/name) for name in files}
    receipt=json.loads(SOURCE.read_bytes())
    certify(sha(RAW)==receipt["sha256"] and sha(HERE/"Frozen.json")==receipt["pin"],"independent tape")
    rows={}
    counts=Counter()
    wanted={"trades":set(),"renewals":set()}
    passive=set()
    disputes=[]
    with RAW.open("rb") as stream:
        while True:
            pos=stream.tell()
            data=stream.readline()
            if not data:break
            rec=json.loads(data)
            key=ours(rec)
            certify(key not in rows,"duplicate independent",key)
            rows[key]=pos
            if "btc" in rec:
                for ref in ("btc","first"):passive.add((key,ref))
            for what in wanted:
                if rec[what]:wanted[what].add(key)
        certify(len(rows)==2952,"path count",len(rows))
        missing=set(rows)
        for lead in csvrows("cases.csv"):
            key=theirs(lead)
            certify(key in missing,"extra path",key)
            missing.remove(key)
            src=read(stream,rows[key])
            compare(dict(start=src["start"],end=src["end"],**src["summary"]),lead,key,"cases",counts,disputes,
                    exclude=("open_cash_cost","decimal_issue"))
        certify(not missing,"missing lead paths",len(missing))
        for lead in csvrows("passive.csv"):
            ref=lead["reference"]
            key=(lead["group"],lead["window"],"renew",lead["scenario"],"")
            certify((key,ref) in passive,"extra passive row",key,ref)
            passive.remove((key,ref))
            src=read(stream,rows[key])
            compare(src[ref],lead,key,ref,counts,disputes)
        certify(not passive,"missing passive records",len(passive))
        for what,remaining in wanted.items():
            for key,group in groupby(csvrows(what+".csv"),theirs):
                certify(key in remaining,"extra grouped transactions",what,key)
                remaining.remove(key)
                src=read(stream,rows[key])
                for a,b in zip(src[what],group,strict=True):
                    compare(a,b,key,what,counts,disputes)
            certify(not remaining,"absent transaction paths",what,len(remaining))
    certify(inputs=={name:sha(REPORTS/name) for name in files},"modified during comparison")
    outcome=dict(pass_all=not disputes,lead_hashes=inputs,frozen=receipt["pin"],replay_receipt=sha(SOURCE),
                 compare_sha256=sha(Path(__file__).resolve()),checks=dict(counts),differences=disputes)
    persist(HERE/("Match.json" if not disputes else "Disagreements.json"),outcome)
    print(json.dumps(outcome,indent=2))
    certify(not disputes,"differences surfaced")


if __name__=="__main__":main()
