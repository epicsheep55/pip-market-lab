"""Independent exact arithmetic for the predeclared TWSE baseline only."""
from bisect import insort
from copy import deepcopy
import csv
from fractions import Fraction
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re


HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]/"first"
PINS = {
    "bulk.bin":"9c5e979a470d8ef2a9fc0e2b7dec9419f35a52d047fafe0c266c17aaf20e62dc",
    "request.json":"392442d2cc81f283c43a8967f70d0091e2baca771b79e4e1ed7c8e54205a79d8",
    "source.json":"6b6680116fc1a0f468a81f155a612f3ca291eab800771797f262655db957b5ae",
    "rows.jsonl":"ad6549a40514f18a6633a083d594f30ee594009216bac3761da22f51f28d39fe",
}
HEADER = "日期,證券代號,證券名稱,成交股數,成交金額,開盤價,最高價,最低價,收盤價,漲跌價差,成交筆數".split(",")
CONSTANT = dict(country="TW",venue="XTAI",source="twse",asof="2026-12-30",
                prior=None,prior_asof=None)


def require(ok,label):
    if not ok:
        raise ValueError(label)


def common(k):
    return (type(k) is str and len(k)==4 and k.isascii() and k.isdigit()
            and k[0]!="0" and k[:2] not in ("91","92"))


def positive(text):
    return (type(text) is str and re.fullmatch(r"(?:0|[1-9][0-9]{0,12})(?:\.[0-9]{1,8})?",text)
            and Fraction(text)>0)


def baseline():
    files = {k:(BASE/k).read_bytes() for k in PINS}
    require({k:sha256(v).hexdigest() for k,v in files.items()}==PINS,"baseline changed")
    src,req = (json.loads(files[k]) for k in ("source.json","request.json"))
    require(src["asof"]==CONSTANT["asof"] and req["sha256"]==PINS["bulk.bin"] and
            src["retrieved_utc"]==req["retrieved_utc"] and req["http_status"]==200,
            "baseline receipt")
    projected = [json.loads(line) for line in files["rows.jsonl"].splitlines()]
    by_code = {x["symbol"]:x for x in projected}
    require(len(projected)==len(by_code)==src["rows"]==1406,"projected scope")
    data = csv.reader(StringIO(files["bulk.bin"].decode("utf-8-sig"),newline=""),strict=True)
    require(next(data)==HEADER,"CSV schema")
    seen,commons = set(),[]
    for roc,k,name,qty,_,_,high,low,closing,_,_ in data:
        require(roc=="1151230" and k not in seen and k in by_code,"raw symbol or date")
        seen.add(k)
        x = by_code[k]
        volume = int(qty) if qty else None
        expected = dict(**CONSTANT,symbol=k,name=name,volume=volume,close_reported=closing or None)
        for key,value in expected.items():
            require(type(x[key]) is type(value) and x[key]==value,"source field "+key)
        require((x["kind"]=="common")==common(k),"class boundary")
        if not common(k):
            continue
        if closing:
            require(positive(closing) and Fraction(low)<=Fraction(closing)<=Fraction(high),"CSV price")
        raw = dict(**expected,kind="common",currency="TWD",price=closing or None,
                   price_kind="close" if closing else "none")
        require(all(x[key]==v for key,v in raw.items()),"raw common projection")
        commons.append(raw)
    require(seen==by_code.keys() and len(commons)==1091,"raw denominator")
    return commons,projected


def independent(rows):
    seen = set()
    ordered = []
    for x in rows:
        k = x["symbol"]
        require(k not in seen,"duplicate security")
        seen.add(k)
        name,volume = x["name"],x["volume"]
        if (not common(k) or any(x[key]!=v for key,v in CONSTANT.items()) or
                (x["kind"],x["currency"],x["price_kind"])!=("common","TWD","close") or
                type(name) is not str or not name or name.strip()!=name or not name.isprintable() or
                type(volume) is not int or volume<=0 or not positive(x["price"])):
            continue
        insort(ordered,(-Fraction(x["price"])*volume,k,x))
    require(len(ordered)>=10,"insufficient coverage")
    require(len({row["name"] for _,_,row in ordered[:10]})==10,"duplicate name at selection")
    return ordered


def compare(result,ordered):
    require(type(result["eligible"]) is int and result["eligible"]==len(ordered),"eligibility count")
    picks = result["picks"]
    require(type(picks) is list and len(picks)==10,"basket count")
    for rank,((negative,k,x),actual) in enumerate(zip(ordered[:10],picks,strict=True),1):
        expected = {key:x[key] for key in ("symbol","name","price","volume","country","venue","currency","kind")}
        expected.update(rank=rank,weight_pct="10")
        for key,v in expected.items():
            require(type(actual[key]) is type(v) and actual[key]==v,f"rank {rank} {key}")
        score = actual["liquidity_twd"]
        require(type(score) is str and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?",score)
                and Fraction(score)==-negative,f"rank {rank} nominal TWD")
    require(sum(Fraction(p["weight_pct"]) for p in picks)==100,"weight total")


def check(result):
    raw,projected = baseline()
    ordered = independent(raw)
    compare(result,ordered)
    compare(result,independent(projected))
    gap = ordered[10][0]-ordered[9][0]
    return dict(universe=len(projected),common=len(raw),eligible=len(ordered),
                leading_zero_excluded=sum(r["symbol"].startswith("0") for r in projected),
                symbols=[k for _,k,_ in ordered[:10]],distinct_names=len({x["name"] for _,_,x in ordered}),
                tied_neighbors=sum(a[0]==b[0] for a,b in zip(ordered,ordered[1:])),
                next_symbol=ordered[10][1],cutoff_gap_twd=str(gap),weight_pct="100")


def fictional():
    rows = []
    for i in range(1,13):
        price,qty = {10:("25.00",4),11:("50",2),12:("10",1)}.get(i,(str(1200-100*i),1))
        rows.append(dict(**CONSTANT,symbol=str(7100+i),name=f"Fictional {i}",currency="TWD",
                         kind="common",price_kind="close",price=price,close_reported=price,
                         volume=qty,isin=None,issuer_id=None,sector=None))
    return rows


def check_selection(select):
    _,projected = baseline()
    def audit(rows):
        ordered = independent(rows)
        copied = deepcopy(rows)
        result = select(copied)
        compare(result,ordered)
    for items in (projected,projected[::-1],projected[::2]+projected[1::2]):
        audit(items)
    fixture = fictional()
    positive_cases = [fixture,fixture[::-1],fixture[1::2]+fixture[::2],
                      fixture[:9]+fixture[10:],fixture[:10]]
    for change in (
            dict(price=None,price_kind="none",close_reported=None),dict(volume=0),dict(volume=None),
            dict(kind="fund"),dict(currency=None),dict(price_kind="none"),
            dict(symbol="0042"),dict(symbol="9101"),dict(symbol="9201"),dict(symbol="7110A"),
            dict(prior="1"),dict(prior_asof="2026-12-29")):
        positive_cases.append(fixture[:9]+[fixture[9]|change]+fixture[10:])
    # Tiny real difference at the tenth rank. A float comparison ties these values.
    exact = fictional()
    for i,row in enumerate(exact[:11]):
        price = "9000000000000" if i<9 else "8000000000000.0000000"+str(i-8)
        row.update(price=price,close_reported=price,volume=1)
    positive_cases.append(exact)
    require(independent(exact)[9][1]=="7111","fictional exact order")
    for rows in positive_cases:
        audit(rows)
    bad = [
        fixture[:9],fixture[:9]+[fixture[9]|dict(volume=0)],
        fixture+[fixture[-1].copy()],fixture+[fixture[1]|dict(currency=None)],
        fixture[:9]+[fixture[9]|dict(name=fixture[0]["name"])]+fixture[10:],
    ]
    for case in bad:
        try:
            select(deepcopy(case))
        except ValueError:
            continue
        raise ValueError("invalid basket selection accepted")
    return dict(input_orderings=3,synthetic_baskets=len(positive_cases),rejected=len(bad))


if __name__=="__main__":
    print(json.dumps(check(json.loads((HERE.parent/"Result.json").read_bytes())),
                     sort_keys=True,allow_nan=False))
