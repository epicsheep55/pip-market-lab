"""Frozen SEC CF archive projection replay, with no network use."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent
FIRST=HERE/"first"
FILES=("Plan.md","Registered.json","Review.md","Owners.json",
       "observe.py","offers.py","project.py","verify.py","checks.py",
       "coverage/class.py","coverage/check.py","critic/check.py","critic/Review.md","critic/Sources.md",
       "first/archive.json","first/opening.json","first/projection.json",
       "first/projected.jsonl","first/rows.jsonl","first/source.json")
PINS={"Plan.md":"9aab8e49c9d466169d68af18b90a18797d88520e9d516ec81b147884e7be335d",
      "coverage/class.py":"cb5ff3814c11a1797a1d283ba00f88c4a7fb602b527ade1f235fbba7717c271e",
      "first/projected.jsonl":"2d38cfbea01c5566727c3c5b176d33b55eceed5215fe6cf9b2b5484c6cf1ce82",
      "first/rows.jsonl":"ebd3ed5a6eafae8d223a5c6c6bfd085fe5cd688f76b03a315be243c9d3556ac2"}


def need(test):
    if not test:
        raise AssertionError("CF receipt mismatch")


def read(path):
    return (HERE/path).read_bytes()


def hashes():
    return {n:sha256(read(n)).hexdigest() for n in FILES}


def load(name):
    return run_path(str(HERE/name))


def proof():
    need(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and __debug__)
    h=hashes()
    need(all(h[n]==v for n,v in PINS.items()))
    need({x.name for x in FIRST.iterdir()}=={name.split("/")[-1] for name in FILES if name.startswith("first/")})
    owners=json.loads(read("Owners.json"))
    need([o["id"] for o in owners]==["dataset","coverage","critic"])
    need(all(o.keys()=={"id","task","file"} and o["file"] in FILES and o["task"] for o in owners))
    reg=json.loads(read("Registered.json"))
    archive=json.loads(read("first/archive.json"))
    need(reg["plan_sha256"]==h["Plan.md"]==archive["plan_sha256"])
    need(reg["registered_utc"]==archive["registered_utc"]<archive["started_utc"]<=archive["retrieved_utc"])
    need(archive["archive_sha256"]=="a3deb30c29df92f8a1676638b7304d6018197fa001971174b96a9012db1d23b8")
    need(archive["bytes"]==247202)
    model=load("offers.py")
    classified=load("coverage/class.py")["classify"]
    original=load("checks.py")["check"](load("observe.py"),load("project.py"),model,classified)
    controls=load("coverage/check.py")["check"](classified)
    need(sum(controls.values())==105)
    rebuilt=model["rebuild"](FIRST)
    need(all(data==(FIRST/name).read_bytes() for name,data in rebuilt.items()))
    independent=load("critic/check.py")["check"](FIRST)
    published=json.loads(rebuilt["source.json"])
    entries=[json.loads(s) for s in rebuilt["rows.jsonl"].splitlines()]
    need(published["rows"]==independent["scope"]["reviewable"]==len(entries)==177)
    need(published["issuer_count"]==independent["scope"]["original_issuers"]==166)
    need(independent["terms"]["revenue_share"]==published["flags"]["revenue_share"]==7)
    need(published["groups_with_warnings"]=={"C/A":40,"C-W":1,"C/A-W":1})
    need(published["categories"]["chronology"]==independent["chronology"])
    need(independent["synthetic"]["rejected_mutations"]==25)
    need(independent["revenue_amendments"]==published["revenue_amended"]==3)
    need(all(published["flags"][k]==independent["terms"][k]==0 for k in ("payment_cap","valuation_cap","royalty")))
    need(Counter(Counter(x["cik"] for x in entries).values())=={1:161,2:3,5:2})
    need(sum(r["issuer"] is not None for r in entries)==168)
    need(all(x["accession_url"] in read("Review.md").decode("utf-8") for x in entries if x["revenue_share"]))
    return dict(scope="Q3 2026 original issuer-file groups, original terms, no contract verification",
                sha256=h,raw_archive_retained=False,network_calls_during_reproduction=0,
                extraction_controls=original,classifier_checks=controls,independent=independent)


def encode():
    return (json.dumps(proof(),sort_keys=True,indent=2)+"\n").encode("ascii")


def verify():
    receipt=read("Receipt.json")
    need(hashes()==json.loads(receipt)["sha256"])
    need(receipt==encode())
    print("PASS  177 original offers, 166 issuer CIKs, 7 revenue labels, 3 amended, no cap established")


if __name__=="__main__":
    verify()
