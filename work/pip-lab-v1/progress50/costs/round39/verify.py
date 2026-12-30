"""PIP-364. Verify two archived feeds and the isolated historical size test."""
import csv
from decimal import Decimal as D, getcontext
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from runpy import run_path
import sys

ROOT=Path(__file__).resolve().parent
LAB=ROOT.parents[2]
MEMBERS={
    "impulse":"kucoin", "reversal":"binance", "breadth":"kucoin_rules",
    "distance":"binance_rules", "churn":"effects", "efficiency":"reason",
    "range_room":"intervals", "separation":"nearest", "critic":"challenge",
}
PINS={
    "progress50/costs/round39/Plan.md":"9928cc6fa9bf8a7e0fa9b5f438b4f427ae7bc920b56f22cc7e6c19f7b2c2ec8a",
    "progress50/ideas/round37/Plan.md":"819693394e32e5f353533e872a59458520f0894d910c050e5816bb36ce1bc1e5",
    "progress50/source/Plan.md":"c7cee948f3e265dfe054a42bddf22443416b5a0db95fb82217003c1384435420",
    "progress50/transfer/Plan.md":"fcdee982f199c2a978683d1f0277485b5326ad21d3b2d82018ea3f36be410945",
    "progress50/transfer/history.py":"482726a4a9406b89d73ab176d1e5495b4d5622f8f64c0855340007a9a0ad769b",
    "progress50/transfer/Receipt.json":"4d5f4f733c8659f12fce53b3226401b55c76320b462f76aefaa44a3d219b1315",
    "teams/quantity_hold/Rules.json":"92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e",
    "teams/quantity_hold/replay.py":"361d571f590a83d4176f49261c1df246f770e059528aa49a40a4c421262bb7f4",
    "teams/quantity_hold/Source.json":"cbfd7b2870420b40fc079eb16d04e8252143f7e4c1f3a9230b67d4a543796f1e",
    "runs/brief29/margin/check.py":"d02bdbdb044310bda85ac31fcddd1375b86ac53badae082e0fe9552f417c8bc9",
    "teams/net_hold/data.py":"2baa6812ce9fab12e5da676553b73144aa944c3162fb78093612721be7237b7d",
    "teams/quantity_hold/Plan.md":"64d5e5042c73fe323eb961c568b81098ea50d4a29a6af5ae90ba9085b7e8eb6a",
    "teams/spot_fit_213/kucoin_quotes.json":"7c70eb33bd7408f43a697cba945949b2c564abc43c9004054e6962d2f3e2ae76",
    "teams/spot_fit_213/kucoin_rules.json":"b7d1db0e2c2223ead33e1974795735df76aae3440b33b98928e2dbf50732e74d",
    "inputs/majors.json":"1ad74670e29771cdcafae4ba828b389dac7309f3ef3a6da488ef2c6c653cbe32",
    "later_archive/Manifest.json":"d3bf659e2ffd8cfc24c7777da16c094f2b2f361e4b2ae84b907abe9a39130ed6",
}
META=[
    "teams/spot_fit_213/Receipt.json","teams/spot_fit_213/Sources.md",
    "teams/quantity_hold/Receipt.json","teams/quantity_hold/Freeze.json",
    "field/0.json","field/1.json","field/sample.py","field/Design.json",
    "field/comparison-6.json","three_places/Reference.json","three_places/Source.json",
    "teams/affordable_path/README.md","progress50/source/README.md",
]


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def exact(obj):
    if type(obj) in (F,D):
        return str(obj)
    raise TypeError(type(obj))


def encode(obj):
    return (json.dumps(obj,indent=2,sort_keys=True,allow_nan=False,default=exact)+"\n").encode("ascii")


def store(name,body,save):
    path=ROOT/name
    if save:
        with path.open("xb") as f:
            f.write(body)
    assert body==path.read_bytes(), name
    return digest(path)


def seal(save):
    for name,pin in PINS.items():
        assert digest(LAB/name)==pin,name
    modules=["limits.py","verify.py"]+[k+"/"+v+".py" for k,v in MEMBERS.items()]
    modules+=["breadth/Note.md","distance/Note.md","range_room/Note.md"]
    payload=dict(inputs=PINS, references={k:digest(LAB/k) for k in META},
                 scripts={k:digest(ROOT/k) for k in modules})
    return store("Frozen.json",encode(payload),save)


def counts(rows):
    body=StringIO(newline="")
    columns=("feed","symbol","extra_micro","decisions","accepted","refused","percent_fit",
             "first_principal","first_base_min","other_first","base_only","floor_only","both",
             "no_extra","no_commission","no_fees","no_buy_tick","no_buy_adverse","no_step",
             "lowest_close","highest_close","nearest_rejected","nearest_utc","nearest_fitting_cent","change_usd")
    out=csv.DictWriter(body,fieldnames=columns,lineterminator="\n")
    out.writeheader()
    for r in rows:
        row={n:r[n] for n in columns[:6]}
        nx=r["nearest"] or {}
        floor=r["ordered"].get("principal",0)
        minimum=r["ordered"].get("base_min",0)
        row.update(percent_fit=f"{100*D(r['accepted'])/r['decisions']:.4f}",
                   first_principal=floor,first_base_min=minimum,other_first=r["refused"]-floor-minimum,
                   lowest_close=r["minimum_observed"],highest_close=r["maximum_observed"],
                   nearest_rejected=nx.get("price"),nearest_utc=nx.get("utc"),
                   nearest_fitting_cent=nx.get("closest_cents"),change_usd=nx.get("change"))
        row.update({k:r["overlap"].get(k,0) for k in ("base_only","floor_only","both")})
        row.update(r["without_one_component"])
        out.writerow(row)
    return body.getvalue().encode("ascii")


def ranges(windows):
    body=StringIO(newline="")
    writer=csv.writer(body,lineterminator="\n")
    writer.writerow(["symbol","extra_micro","band","first_inclusive_usd","last_inclusive_usd"])
    for row in windows:
        for i,(a,b) in enumerate(row["cents"],1):
            writer.writerow([row["symbol"],row["extra_micro"],i,f"{D(a)/100:.2f}",f"{D(b)/100:.2f}"])
    return body.getvalue().encode("ascii")


def calculate(fingerprint):
    getcontext().prec=50
    mods={k:run_path(str(ROOT/k/(v+".py"))) for k,v in MEMBERS.items()}
    lead=run_path(str(ROOT/"limits.py"))
    tests={k:m["tests"]() for k,m in mods.items()}
    assert all(type(n) is int and n>0 for n in tests.values())
    sources={k:mods[k]["verify"](LAB) for k in ("breadth","distance")}
    raw=json.loads((LAB/"teams/quantity_hold/Rules.json").read_bytes())
    rules={k:{a:D(b) for a,b in values.items()} for k,values in raw.items()}
    assert tuple(rules)==lead["NAMES"]
    print("Controls",tests,flush=True)
    result=lead["analyze"](LAB,rules,mods)
    assert len(result["rows"])==28 and result["symbol_feed_times"]==27_272
    assert result["fee_comparisons"]==54_544
    return dict(frozen=fingerprint,checks=tests,evidence=sources,rules=raw,simulated_only=True,
                verified_quotes=0,orders=0,approval=False,**result)


if __name__=="__main__":
    if not (__debug__ and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
            and sys.version_info[:2]==(3,12) and sys.argv[1:] in ([],["freeze"],["save"])):
        raise SystemExit("Use Python 3.12 -B -I -S verify.py [freeze|save]")
    freeze=sys.argv[1:]==["freeze"]
    saved=seal(freeze)
    print("Frozen",saved,flush=True)
    if not freeze:
        save=sys.argv[1:]==["save"]
        report=calculate(saved)
        outputs={"Results.json":encode(report),"Counts.csv":counts(report["rows"]),
                 "Intervals.csv":ranges(report["intervals"])}
        assert seal(False)==saved
        for file,b in outputs.items():
            print(file,store(file,b,save))
        print(report["boundary_checks"],"direct cents",report["fee_comparisons"],"decision comparisons")
