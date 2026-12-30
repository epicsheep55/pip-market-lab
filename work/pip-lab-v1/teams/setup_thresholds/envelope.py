"""Post-seal independent comparison and sharp scalar mark test."""
from collections import Counter
from fractions import Fraction as Q
from hashlib import sha256
import csv
import json
from math import ceil,floor
from pathlib import Path

HERE=Path(__file__).resolve().parent
if not __debug__:
    raise RuntimeError("Requires assertions")


def read(file,expected):
    blob=(HERE/file).read_bytes()
    assert sha256(blob).hexdigest()==expected
    return blob.decode("utf8")


def check_pair(r,item):
    assert min(item["proposal_micro"],item["initial_max_micro"])==int(r["provisional_micro"])
    assert item["chosen_micro"]==int(r["selected_micro"])
    assert item["low_micro"]==int(r["interval_low_micro"])
    assert min(item["proposal_micro"],item["high_micro"])==int(r["interval_high_micro"])
    assert dict(none="impossible",proposed="room",smaller="smaller")[item["any_size"]]==r["any_size"]
    assert item["chosen_fits_assumed_charges"]==(r["financial"]=="possible")
    assert item["unexpected_extra_debit_blocked"]==(r["copied_policy"]=="unmodeled_SOL")


def raw_before_slip(n):
    candidate=floor(Q(10000,9925)*(n-1))+1
    assert ceil(Q(9925,10000)*candidate)==n
    return candidate


def result(r):
    # Work in millionths of a dollar. Mark is the minimum lot at the vote price.
    p=int(r["selected_micro"])
    strict=Q(int(r["strict_boundary_1e11"]),100000)
    lower=Q(97,103)*p
    key=dict(sol=int(r["sol"]),target_bytes=int(r["target_bytes"]),new_accounts=r["new_accounts"],
             proposal=int(r["proposal_micro"]),selected=p)
    if r["financial"]!="possible":
        return dict(**key,status="already_excluded")
    assert Q(97,100)*p>strict
    if lower>strict:
        return dict(**key,status="minimum_lot_guaranteed_by_price_band")
    tokens=ceil(lower)
    buy=raw_before_slip(tokens)
    reverse=ceil(Q(97,100)*p)
    quote=raw_before_slip(reverse)
    fresh=Q(103,100)
    assert Q(97,100)*p<=tokens*fresh<=buy*fresh<=Q(103,100)*p
    assert Q(97,100)*tokens*fresh<=reverse<=quote<=Q(103,100)*tokens*fresh
    assert reverse>=int(r["return95_micro"]) and reverse>strict
    assert tokens*fresh>strict
    verdict="minimum_lot_can_fail" if tokens<=strict else "no_6_decimal_witness"
    return dict(**key,status=verdict,strict_micro=str(strict),vote_min_value_micro=tokens,
                fresh_min_value_micro=str(tokens*fresh),buy_quoted_atoms=buy,
                reverse_quoted_micro=quote,reverse_min_micro=reverse)


def main():
    plan="aa9b86f6eb6f99b89c10d41557a107561c652a24d3b66f7e8f6697e9c678facc"
    read("EnvelopePlan.md",plan)
    proof="85953a12df0572f353c0485c10cf6b89b46a10f56bdcaf9ebc597f97324b5ac9"
    grid="b391784a887061d609eff2cbd674594e8a8cea7fdbcfdbbd9e63a5b6208fbb66"
    lookup={(x["sol"],x["target_bytes"],x["new_accounts"],x["extra_bytes"],x["proposal_micro"]):x
            for x in json.loads(read("critic/proof.json",proof))["rows"]}
    records=[r for r in csv.DictReader(read("Grid.csv",grid).splitlines())
             if r["size_mode"]=="copied_size" and r["group"]=="main"]
    assert len(records)==len(lookup)==162
    for r in records:
        k=int(r["sol"]),int(r["target_bytes"]),("none","target","both").index(r["new_accounts"]),int(r["tracker_bytes"]),int(r["proposal_micro"])
        check_pair(r,lookup.pop(k))
    assert not lookup
    test=[result(r) for r in records if r["tracker_bytes"]=="0"]
    assert len(test)==54
    data=dict(inputs=dict(plan=plan,grid=grid,critic=proof,code=sha256(Path(__file__).read_bytes()).hexdigest()),
              critic_rows_compared=len(records),mark_counts=Counter(r["status"] for r in test),rows=test)
    content=(json.dumps(data,indent=2)+"\n").encode()
    output=HERE/"Envelope.json"
    if output.exists():
        assert output.read_bytes()==content
    else:
        with output.open("xb") as f:
            f.write(content)
    print(data["mark_counts"],sha256(content).hexdigest())
    for r in test:
        if "vote_min_value_micro" in r:
            print(r)


if __name__=="__main__":
    main()
