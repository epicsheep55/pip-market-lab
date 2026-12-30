"""Export independently labeled synthetic records before inspecting any patch."""
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import json, runpy, sys

HERE=Path(__file__).resolve().parent
OWNERS=("execution","cash_cap","exact_units","fee_room","stop_gap","lot_floor",
        "repeat_asset","setup_cost","quote_guard","critic")
SEED=runpy.run_path(str(HERE/"seed.py"))["seed"]
ORIGINAL="2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c"


def lead():
    for side in ("buy","sale"):
        for name,value,kind in (("absent_value",None,"ambiguous"),("padded","00","ambiguous"),
                ("number",0,"consistent"),("text","0","consistent"),("boolean",False,"malformed"),
                ("decimal",Decimal("0"),"malformed"),("floating",0.0,"malformed"),
                ("negative",-1,"malformed"),("excess","18446744073709551616","malformed"),
                ("non_ascii","０","malformed"),("whitespace","0 ","malformed"),
                ("zero_mismatch","1","contradiction")):
            ok=kind=="consistent"
            row=SEED(side+"_amount_"+name,"keep" if ok else "hold",kind,
                     "Check an explicit zero fee amount and type independently of the fee rate.")
            q=row[side]
            q.update(feeBps=0,feeMint=q["outputMint"],
                     platformFee=dict(feeBps=0,feeMint=q["outputMint"],amount=value))
            yield row
    for side in ("buy","sale"):
        row=SEED(side+"_absent","hold","original_hold","A missing leg cannot give a complete pair.")
        row[side]=None
        yield row
    for difference in (-1,1):
        row=SEED("resale_"+str(difference),"hold","original_hold","A self-consistent sale reprices another quantity.")
        row["sale"]=runpy.run_path(str(HERE/"seed.py"))["leg"](992600+difference,False)
        yield row


def encode(x):
    return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False,
                      default=lambda n:{"$decimal":str(n)} if type(n) is Decimal and n.is_finite() else
                      (_ for _ in ()).throw(TypeError("unsupported number"))).encode("ascii")


def generate():
    corpus=[]
    expectations={}
    ids=set()
    stats={}
    for owner in OWNERS:
        fn=lead if owner=="execution" else runpy.run_path(str(HERE/owner/"cases.py"))["cases"]
        vectors=list(fn())
        assert encode(vectors)==encode(list(fn()))
        tally=Counter()
        for row in vectors:
            key=owner+"/"+row["id"]
            assert key not in ids and type(row["id"]) is str
            ids.add(key)
            kind=row["kind"]
            assert kind in ("consistent","ambiguous","contradiction","malformed","original_hold")
            assert row["expect"]==("keep" if kind=="consistent" else "hold")
            if owner!="quote_guard":assert row["prior_buy"] is row["prior_sale"] is None
            signature=sha256(encode({k:row[k] for k in
                ("quantity","candidate","prior_buy","prior_sale","buy","sale")})).hexdigest()
            assert expectations.setdefault(signature,row["expect"])==row["expect"],key
            corpus.append(dict(row,id=key))
            tally[kind]+=1
        stats[owner]=dict(rows=len(vectors),counts=tally)
    return dict(original_sha256=ORIGINAL,version=1,synthetic_only=True,
                distinct_inputs=len(expectations),owners=stats,cases=corpus)


if __name__=="__main__":
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    data=generate()
    payload=encode(data)+b"\n"
    path=HERE/"Corpus.json"
    if sys.argv[1:]==["--record"]:
        with path.open("xb") as file:file.write(payload)
    elif sys.argv[1:]!=["--probe"]:
        assert not sys.argv[1:] and path.read_bytes()==payload
    print(len(data["cases"]),data["distinct_inputs"],Counter(r["kind"] for r in data["cases"]))
    print(sha256(payload).hexdigest())
