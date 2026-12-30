"""Offline, deterministic verification. Does not call a collector or reopen a source."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent
MAIN=HERE/"first"
HIST=HERE/"history"
CODE=("adapter.py","fetch.py","history_reader.py","settlement.py","checks.py","verify.py",
      "coverage/check.py","coverage/kind.py","coverage/Limits.md","critic/check.py","critic/Sources.md","critic/Review.md",
      "Owners.json","Review.md","FirstFailure.json","Calendar.json","Cautions.json")
ROOTS={
    "first/inputs/nasdaq.txt":"8a5f9fe98c6ec5f78ca99d127f34d9df4041474c6ab9c6704ad9129d9c315948",
    "first/inputs/sec.json":"e9e87a6f8a8a678a7072636fa0c0f67db8a77d603ccf74402ac339bbf151cf33",
    "first/rows.jsonl":"98af5817bced9ad9c9739c2592c3bd0e576c8fa6ff0f0ef6d3a363ba402318b2",
    "history/projection.jsonl":"57ecac887c60f528b4f24b124ac5961a96c141f0aa3025323599176c9b753927",
    "history/rows.jsonl":"362509cb3a9cfe51e35034848a15bcd572454e2bfc71b8325cad9db86b167969",
}
DATA=(*ROOTS,"first/inputs/nasdaq.receipt.json","first/inputs/sec.receipt.json",
      "first/dispositions.jsonl","first/source.json","history/input.receipt.json",
      "history/source.json","history/dispositions.jsonl")


def need(test):
    if not test:
        raise AssertionError("US source audit mismatch")


def read(relative):
    return (HERE/relative).read_bytes()


def load(relative):
    return run_path(str(HERE/relative))


def hashes():
    return {n:sha256(read(n)).hexdigest() for n in (*CODE,*DATA)}


def proof():
    need(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and __debug__)
    digests=hashes()
    need(all(digests[n]==v for n,v in ROOTS.items()))
    owners=json.loads(read("Owners.json"))
    need([x["id"] for x in owners]==["dataset","coverage","critic"])
    need(all(set(x)=={"id","file","task"} and x["file"] in CODE and x["task"] for x in owners))
    lib=load("adapter.py")
    hist=load("history_reader.py")
    checks=load("checks.py")
    # No outbound operations during verification. All transport checks use a local substitute.
    tests=dict(transport=checks["transport"](load("fetch.py")),issues=checks["issues"](lib),
               redaction=checks["terms"](load("settlement.py")),history=checks["panel"](lib,hist))
    for root,blobs in ((MAIN,lib["rebuild"](MAIN)),(HIST,hist["rebuild"](HIST,MAIN))):
        need(set(blobs)=={"source.json","rows.jsonl","dispositions.jsonl"})
        need(all((root/key).read_bytes()==value for key,value in blobs.items()))
    inventory=json.loads(read("first/source.json"))
    history=json.loads(read("history/source.json"))
    need(inventory["rows"]==8852 and inventory["status"]=="ok" and history["status"]=="partial")
    need(inventory["issuer_links"]==4121 and inventory["excluded"]["test"]==8)
    need(history["archive_receipt"]["sha256"]=="54161a47a2ede1b12b7ede8a8385243220a1e1b44c90c7071716607f307f099a")
    need(history["archive_receipt"]["raw_lines"]==57117 and history["archive_receipt"]["projected"]==57115)
    need(history["rows"]==3531 and history["price_rows"]==3517 and history["prior_rows"]==1577)
    need(history["rows"]+sum(history["excluded"].values())==inventory["rows"])
    raw=[json.loads(x) for x in read("history/rows.jsonl").splitlines()]
    for name,func in (("Calendar.json","calendar"),("Cautions.json","stricter")):
        need(lib["document"](checks[func](raw))==read(name))
    classes=load("coverage/check.py")["check"](load("coverage/kind.py")["classify"])
    need(sum(classes.values())>=211)
    critical=load("critic/check.py")["check"](MAIN)
    need(critical["directory"]["rows"]==inventory["rows"] and critical["directory"]["prices"]==0)
    need(critical["history"]["references"]==history["price_rows"] and
         critical["history"]["previous_sessions"]==history["prior_rows"])
    need(critical["synthetic"]["rejected_mutations"]>=19)
    return dict(scope="Private US directory and conditional November references only",
                original_us_price_archive_retained=False,local_projection_verified=True,
                external_api_calls_in_verification=0,sha256=digests,classes=classes,
                adverse=tests,independent=critical)


def encode():
    return (json.dumps(proof(),sort_keys=True,indent=2)+"\n").encode("ascii")


def verify():
    saved=read("Receipt.json")
    need(hashes()==json.loads(saved)["sha256"])
    need(saved==encode())
    print("PASS  8852 directory rows, 3517 conditional historical references, 1577 adjacent priors")


if __name__=="__main__":
    verify()
