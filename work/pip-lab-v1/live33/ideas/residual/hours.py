"""Read-only count of observed PIP-464 requests which collide without planned hours."""
from collections import Counter
import csv
from decimal import Decimal
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
RUN = "a04a449f67fe1ad71676eca3209532460bf139326c55b997b28f6db856e92562"
ARCHIVE = "4f910382c496caa1c0d597c2955514cd025fab527a6c1f4571380548c83f8f4d"
REUSE = "528e13476db9b2e7066db6d1c5c69c213ad06a4dbb35f65058aca5a89257cdfe"


def read(name,pin):
    data = (HERE/name).read_bytes()
    if sha256(data).hexdigest() != pin:
        raise ValueError(f"Input changed: {name}")
    return data


def audit():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    run = json.loads(read("../Run.json",RUN))
    reuse = json.loads(read("CrossReuse.json",REUSE))
    read("inventory.py",ARCHIVE)
    cache = run_path(str(HERE/"inventory.py"))["inventory"]()
    prior = {k[:-1]:k[-1] for k in cache}
    assert len(prior)==len(cache)
    assert run["files"]["Uses.csv"]==reuse["inputs"]["Uses.csv"]
    data = read("../Uses.csv",run["files"]["Uses.csv"])
    choices = {}
    clashes = {}
    counts = Counter()
    visited = 0
    for row in csv.DictReader(StringIO(data.decode("ascii"))):
        if row["signal"]==row["execution"]:
            continue
        visited += 1
        small = (row["execution"],row["micro"],row["decision"],row["symbol"],Decimal(row["cap"]))
        hold = int(row["hours"])
        assert choices.setdefault(small,hold)==hold
        if small not in prior or prior[small]==hold:
            continue
        assert (*small,hold) not in cache and row["origin"]!="original"
        counts[row["origin"]] += 1
        clashes.setdefault((*small,hold),[]).append(row["window"])
    assert visited==reuse["uses"] and counts["cross_new"]==len(clashes)
    witnesses = [dict(execution=k[0],micro=k[1],decision=k[2],symbol=k[3],cap=str(k[4]),
                      original_hours=prior[k[:-1]],required_hours=k[-1],windows=v)
                 for k,v in sorted(clashes.items())]
    return dict(run=RUN,reuse=REUSE,examined=visited,actual_false_hits=0,
                false_original_candidates_if_hours_omitted=sum(counts.values()),
                first_cross_keys=len(clashes),repeated_uses=counts["cross_repeated"],
                distinct_decision_coins=len({(k[2],k[3]) for k in clashes}),
                witnesses=witnesses,wrong_tickets_priced=0)


def verify():
    if json.loads((HERE/"Hours.json").read_bytes()) != audit():
        raise ValueError("Scheduled duration collision witness changed")
    print("PIP-464 scheduled-hour collision witness verified.")


if __name__=="__main__":
    verify()
