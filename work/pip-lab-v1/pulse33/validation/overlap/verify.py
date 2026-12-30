"""Read-only TWSE date and unit reconciliation. No imports from the collection."""
from collections import Counter
import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parents[2]/"world33/execution/first"
CURRENT = HERE.parent/"first"
TAIPEI = timezone(timedelta(hours=8))
HEADER = "日期,證券代號,證券名稱,成交股數,成交金額,開盤價,最高價,最低價,收盤價,漲跌價差,成交筆數".split(",")
OLD = {
    "source.json":"580cd423f9afce993f860644c82586fa9beb53872660d040ef8efe783640164d",
    "rows.jsonl":"ad6549a40514f18a6633a083d594f30ee594009216bac3761da22f51f28d39fe",
    "twse/diagnostic/request.json":"1234f727011319452924d3c614fbf2b846212559cdf28a640fdf8df47590c606",
    "twse/diagnostic/bulk.bin":"9c5e979a470d8ef2a9fc0e2b7dec9419f35a52d047fafe0c266c17aaf20e62dc",
}
NEW = {
    "source.json":"6b6680116fc1a0f468a81f155a612f3ca291eab800771797f262655db957b5ae",
    "request.json":"392442d2cc81f283c43a8967f70d0091e2baca771b79e4e1ed7c8e54205a79d8",
    "rows.jsonl":OLD["rows.jsonl"],
    "bulk.bin":OLD["twse/diagnostic/bulk.bin"],
}


def need(value,problem):
    if not value:
        raise ValueError(problem)


def unique(pairs):
    data = dict(pairs)
    need(len(pairs)==len(data),"duplicate JSON key")
    return data


def decode(blob):
    return json.loads(blob,object_pairs_hook=unique)


def stamp(label):
    dt = datetime.fromisoformat(label)
    need(label.endswith("Z") and dt.utcoffset()==timedelta(0),"expected UTC retrieval")
    return dt


def civil(roc):
    need(re.fullmatch("[0-9]{7}",roc),"ROC syntax")
    return date.fromisoformat(str(1911+int(roc[:3]))+"-"+roc[3:5]+"-"+roc[5:])


def units(symbol):
    """Apply the local symbol evidence only to these covered daily files."""
    need(symbol.isascii() and symbol.isalnum() and 4<=len(symbol)<=6,"security code")
    code,extra = symbol[:4],symbol[4:]
    need(code.isdecimal(),"code base")
    prefix = code[:2]
    if prefix=="00":
        if len(extra)==2 and extra[0].isdigit():
            if extra[-1] in "CKMSV":
                return "fund",None
            if extra[-1] in "ABDLRTU":
                return "fund","TWD"
        need(symbol.isdigit() and int(symbol)>0,"unknown fund")
        return "fund","TWD"
    if prefix in ("01","02"):
        need(len(extra)==2 and extra[0].isdigit(),"trust or note")
        if prefix=="01":
            need(extra[-1]=="T","reit")
            return "reit","TWD"
        need(extra[-1] in "0123456789BLRS","note")
        return "other","TWD"
    if prefix=="91":
        need(not extra or len(extra)==2 and extra.isdigit(),"receipt")
        return "other","TWD"
    need(not code.startswith(("0","92")),"unclassified symbol")
    if not extra:
        return "common","TWD"
    need(re.fullmatch("[A-Y]|Z[1-9]|G[A-C]",extra),"preferred suffix")
    return "preferred","TWD"


def positive(text):
    need(re.fullmatch(r"(?:0|[1-9][0-9]{0,12})(?:\.[0-9]{1,8})?",text),"decimal")
    x = Decimal(text)
    need(x>0,"nonpositive")
    return x


def reconstruct(raw,received):
    csv_rows = csv.reader(StringIO(raw.decode("utf-8-sig"),newline=""),strict=True)
    need(next(csv_rows,None)==HEADER,"unexpected source header")
    dates = set()
    result = {}
    for fields in csv_rows:
        need(len(fields)==len(HEADER),"width")
        roc,code,name,qty,_,_,high,low,mark,change,_ = fields
        dates.add(civil(roc))
        need(code not in result and name.strip(),"duplicate or ambiguous identity")
        kind,ccy = units(code)
        need(not qty or re.fullmatch(r"0|[1-9][0-9]{0,17}",qty),"volume")
        if mark:
            need(positive(low)<=positive(mark)<=positive(high),"range")
        need(re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?",change),"change")
        result[code] = dict(name=name,kind=kind,currency=ccy,volume=int(qty) if qty else None,
                            close_reported=mark or None,price=mark if ccy and mark else None,
                            zero_change=Decimal(change)==0)
    need(len(dates)==1,"no unique reported day")
    d = dates.pop()
    need(date(2017,5,1)<=d<=received.astimezone(TAIPEI).date(),"unavailable date")
    return d,result


def summary(rows):
    def count(f):
        return sum(1 for item in rows.values() if f(item))
    amounts = dict(rows=len(rows),leading_zero=sum(k.startswith("0") for k in rows),
        kinds=dict(sorted(Counter(x["kind"] for x in rows.values()).items())),
        closes_by_kind=dict(sorted(Counter(x["kind"] for x in rows.values() if x["price"]).items())),
        supported=count(lambda x:x["price"]),printed=count(lambda x:x["close_reported"]),
        missing=count(lambda x:not x["close_reported"]),unknown_currency=count(lambda x:not x["currency"]),
        unit_hold_printed=count(lambda x:not x["currency"] and x["close_reported"]),
        missing_volume=count(lambda x:x["volume"] is None),
        blank_with_volume=count(lambda x:not x["close_reported"] and (x["volume"] or 0)>0),
        zero_change_blank=count(lambda x:x["zero_change"] and not x["close_reported"]),
        zero_change_unit_hold=count(lambda x:x["zero_change"] and not x["currency"] and x["close_reported"]),
        zero_change_supported=count(lambda x:x["zero_change"] and x["price"]),
        zero_change_common=count(lambda x:x["zero_change"] and x["kind"]=="common" and x["price"]))
    need(amounts["rows"]==amounts["supported"]+amounts["unit_hold_printed"]+amounts["missing"],
         "mark partition")
    return amounts


def reconcile(left,right):
    old_day,old = left
    new_day,new = right
    matched = old.keys() & new.keys()
    categories = Counter()
    for k in matched:
        a,b = old[k],new[k]
        if a["name"]!=b["name"] or a["kind"]!=b["kind"]:
            status = "identity_changed"
        elif a["currency"]!=b["currency"]:
            status = "unit_changed"
        elif not a["price"] or not b["price"]:
            status = "both_unpriced" if not a["price"] and not b["price"] else (
                "previous_only" if a["price"] else "current_only")
        else:
            status = "equal" if positive(a["price"])==positive(b["price"]) else "changed"
        categories[status]+=1
    need(sum(categories.values())==len(matched),"unreconciled scope")
    same = old_day==new_day
    return dict(order="same_date" if same else "forward" if old_day<new_day else "reversed",
                matched=len(matched),added=len(new.keys()-old.keys()),removed=len(old.keys()-new.keys()),
                partition=dict(sorted(categories.items())),
                same_date_revisions=categories["changed"] if same else 0,
                forward_mark_pairs=categories["changed"]+categories["equal"] if new_day>old_day else 0)


def controls():
    """Tiny fictional records. No market observations enter these tests."""
    when = stamp("2026-12-30T16:00:01Z")
    sample = ["1151230","0042","Fictional","13","100","7","9","6","8","0","1"]
    def edit(**edits):
        out = sample[:]
        for k,v in edits.items():
            out[int(k)] = v
        return out
    def file(*rows):
        return ("\n".join(",".join(r) for r in (HEADER,*rows))+"\n").encode()
    def parse(*rows):
        return reconstruct(file(*rows),when)
    base = parse(sample)
    d,r = base
    need(d.isoformat()=="2026-12-30" and when.astimezone(TAIPEI).date()>d and
         set(r)=={"0042"},"rollover or symbol")
    another = parse(edit(**{"8":"8.00"}))
    need(reconcile(base,another)["partition"]=={"equal":1},"decimal representation")
    correction = reconcile(base,parse(edit(**{"8":"8.01"})))
    need(correction["same_date_revisions"]==1 and not correction["forward_mark_pairs"],"revision")
    next_day = parse(edit(**{"0":"1151231"}))
    need(reconcile(base,next_day)["forward_mark_pairs"]==1 and
         reconcile(next_day,base)["forward_mark_pairs"]==0,"date order")
    blank = parse(edit(**{"8":""}))
    need(summary(blank[1])["blank_with_volume"]==1 and
         reconcile(base,blank)["partition"]=={"previous_only":1} and
         reconcile(blank,base)["partition"]=={"current_only":1},"volume substitution")
    foreign = parse(edit(**{"1":"00123K"}))
    need(summary(foreign[1])["zero_change_unit_hold"]==1 and
         reconcile(foreign,foreign)["partition"]=={"both_unpriced":1},"unsupported unit")
    need(reconcile(base,foreign)["matched"]==0 and reconcile(base,foreign)["added"]==1 and
         reconcile(base,foreign)["removed"]==1,"changed symbols")
    for key,value,reason in (("name","Renamed","identity_changed"),("currency","USD","unit_changed")):
        changed = d,{"0042":r["0042"]|{key:value}}
        need(reconcile(base,changed)["partition"]=={reason:1},reason)
    invalid = [(sample,sample),(sample,edit(**{"1":"0043","0":"1151231"})),
               (edit(**{"0":"1150230"}),),(edit(**{"0":"1160101"}),),
               (edit(**{"1":"42"}),),(edit(**{"8":"0"}),),(edit(**{"8":"10"}),)]
    for case in invalid:
        try:
            parse(*case)
        except ValueError:
            continue
        raise ValueError("bad fixture accepted")
    return dict(semantic_checks=9,invalid_records_rejected=len(invalid))


def normalized(blob,day,rows):
    seen = set()
    for line in blob.splitlines():
        x = decode(line)
        k = x["symbol"]
        need(k in rows and k not in seen,"projected identity")
        seen.add(k)
        rebuilt = rows[k]
        expected = dict(country="TW",venue="XTAI",symbol=k,asof=day.isoformat(),prior=None,
                        isin=None,issuer_id=None,sector=None,source="twse",
                        prior_asof=None,price_kind="close" if rebuilt["price"] else "none")
        expected.update({key:value for key,value in rebuilt.items() if key!="zero_change"})
        need(x.keys()==expected.keys(),"projected schema")
        for field,value in expected.items():
            need(type(x[field]) is type(value) and x[field]==value,"normalized "+field)
    need(seen==rows.keys(),"missing records")


def pinned(root,keys):
    files = {}
    for relative,pin in keys.items():
        blob = (root/relative).read_bytes()
        need(sha256(blob).hexdigest()==pin,"changed source "+relative)
        files[Path(relative).name] = blob
    return files


def inspect(files,current):
    src,req = (decode(files[k]) for k in ("source.json","request.json"))
    a,b = (stamp(req[k]) for k in ("requested_utc","retrieved_utc"))
    need(a<=b and src["retrieved_utc"]==req["retrieved_utc"],"retrieval chronology")
    need(req["status"]=="captured" and req["http_status"]==200 and
         req["source_url"]==src["sources"][0] and src["market_timezone"]=="Asia/Taipei" and
         src["status"]=="partial" and src["source"]=="twse","capture identity")
    need(src["hashes"]=={k:sha256(files[k]).hexdigest() for k in ("bulk.bin","rows.jsonl")}
         and req["sha256"]==src["hashes"]["bulk.bin"] and
         req["bytes"]==len(files["bulk.bin"]),"receipt and source disagree")
    d,rows = reconstruct(files["bulk.bin"],b)
    normalized(files["rows.jsonl"],d,rows)
    n = summary(rows)
    age = (b.astimezone(TAIPEI).date()-d).days
    need(src["asof"]==d.isoformat() and src["rows"]==n["rows"] and
         src["age_calendar_days_taipei"]==age,"asof, age or length")
    expected = {k:n[k] for k in ("kinds","closes_by_kind","missing_volume","unknown_currency")}
    expected.update(reported_closes=n["printed"],supported_closes=n["supported"])
    if current:
        expected.update(missing_close=n["missing"],withheld_currency=n["unit_hold_printed"])
        need(src["requested_utc"]==req["requested_utc"] and
             src["server_utc"]==req["server_utc"] and stamp(req["server_utc"])<=b and
             src["publication_utc"] is None and req["last_modified_utc"] is None,
             "receipt clocks or publication")
    need(expected==src["counts"],"source counts")
    return (d,rows),n,b,age


def check():
    before,after = pinned(PREVIOUS,OLD),pinned(CURRENT,NEW)
    old,first,t0,age0 = inspect(before,False)
    new,second,t1,age1 = inspect(after,True)
    gap = (t1-t0)//timedelta(microseconds=1)
    need(gap==4793734440 and [age0,age1]==[0,1],"clock difference")
    match = reconcile(old,new)
    identical = sorted(name for name in before if before[name]==after[name])
    need(identical==["bulk.bin","rows.jsonl"] and old==new and first==second and
         old[0]==date(2026,12,30),"different session or payload")
    need(match==dict(order="same_date",matched=1406,added=0,removed=0,
                     partition={"both_unpriced":38,"equal":1368},
                     same_date_revisions=0,forward_mark_pairs=0),"observed pairing")
    rows = new[1]
    need(rows["1203"]["volume"]>0 and rows["1203"]["close_reported"] is None and
         rows["1203"]["zero_change"] and rows["00625K"]["zero_change"] and
         rows["00625K"]["close_reported"] and rows["00625K"]["price"] is None and
         rows["00643K"]["currency"] is None and rows["00643K"]["close_reported"] is None,
         "observed missing or unknown-unit counterexamples")
    return dict(research_only=True,orders=0,asof=new[0].isoformat(),distinct_dates=1,
                receipt_delta_us=gap,calendar_days_taipei=[age0,age1],
                identical_files=identical,per_capture=first,comparison=match,synthetic=controls())


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True,allow_nan=False))
