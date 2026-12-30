"""No network access. Pass one local zip allowed for the same use and vintage."""
from pathlib import Path
from decimal import Decimal as D
from hashlib import sha256
from zipfile import ZipFile
from io import BytesIO
from itertools import product
from datetime import datetime,timezone
import csv,json,sys
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from ledger import (trial,ceiling,evaluate,indexed,START,ONE,ZERO,CHARGES,study,form_series)
SIZES = ("small","big")
LABELS = list(product(SIZES,range(1,5),range(1,5)))
MONTHS = [y*100+m for y in range(1963,2027) for m in range(1,13) if 196307<=y*100+m<=202610]
def now():
    return datetime.now(timezone.utc).isoformat()
def sha(data):
    return sha256(data).hexdigest()
def load(file):
    return json.loads((HERE/file).read_text(encoding="utf-8-sig"))
def dump(file, values):
    target = HERE/file
    text = json.dumps(values,allow_nan=False,indent=2,sort_keys=True)+"\n"
    if target.exists():
        assert target.read_text(encoding="utf-8")==text, "preserve differing first result"
    else:
        with target.open("x",encoding="utf-8",newline="\n") as stream:
            stream.write(text)
def label(item):
    size,bm,op = item
    if bm in (1,4) and op in (1,4):
        return " ".join((size.upper(),"LoBM" if bm==1 else "HiBM","LoOP" if op==1 else "HiOP"))
    return f"ME{SIZES.index(size)+1} BM{bm} OP{op}"
def safe_number(token, count=False):
    if not token.strip():
        return None
    value = D(token)
    if not value.is_finite():
        return None
    if count:
        return value if value > 0 and int(value)==value else None
    return value if value > -100 and value != D("-99.99") else None
def section(lines,title,count=False):
    assert lines.count(title)==1
    idx = lines.index(title)+1
    assert next(csv.reader([lines[idx]])) == [""] + [label(t) for t in LABELS]
    rows = []
    dates = []
    for row in csv.reader(lines[idx+1:]):
        if not row:
            break
        assert len(row)==33 and len(row[0])==6
        dates.append(int(row[0]))
        rows.append([safe_number(v,count) for v in row[1:]])
    assert dates==MONTHS
    return rows
def archive(path):
    src=load("../Source.json")
    blob=path.read_bytes()
    assert sha(blob)==src["zip_sha256"] and len(blob)==src["zip_bytes"]<=4000000
    with ZipFile(BytesIO(blob)) as z:
        assert z.namelist()==[src["member"]]
        assert z.infolist()[0].file_size==src["csv_bytes"]<=12000000
        csvdata=z.read(src["member"])
    assert sha(csvdata)==src["csv_sha256"]
    lines=[v.strip() for v in csvdata.decode("latin-1").splitlines()]
    assert "202610 CRSP" in lines[0]
    returns=section(lines,"Average Value Weighted Returns -- Monthly")
    counts=section(lines,"Number of Firms in Portfolios",True)
    valid=[r if None not in r and None not in c else None for r,c in zip(returns,counts,strict=True)]
    facts=dict(zip_sha256=sha(blob),csv_sha256=sha(csvdata),months=len(MONTHS),columns=len(LABELS),
               invalid_returns=sum(r.count(None) for r in returns),
               invalid_counts=sum(c.count(None) for c in counts),withheld_months=valid.count(None))
    return dict(labels=LABELS,months=MONTHS,returns=valid),facts

def invented():
    assert len(MONTHS)==760
    a = trial(D(43000),[D(2),ONE])
    assert a.paid==1 and a.end==D(82000) and not a.full
    b = trial(D(44000),[D(".9")])
    assert b.end==D(36000) and b.full and not b.guarded
    assert trial(D("43999.99"),[ONE]).paid==0
    assert trial(D("44000"),[ONE]).paid==1
    assert trial(D("44000"),[D("1.10")]).kept
    assert ceiling(D(44000),[D("1.10")])[0]==D(4000)
    assert ceiling(D(50000),[ONE,ONE])==(ZERO,D(5000))
    assert ceiling(D(41000),[D(3)])[0]==D(1000)
    assert ceiling(D(88000),[D(".8")])[0]<ZERO
    assert ceiling(D(88000),[ZERO])[0]<ZERO
    c,d,*_ = evaluate([D("2")]+[ONE]*23,[ONE]*12,"base")
    fee,drag = CHARGES["base"]
    assert abs(d.saved - START*(ONE-fee)/(ONE+fee)*(ONE-drag)**24)<D("1e-30")
    assert c.saved==2*d.saved
    e = trial(D(100000),[D(".6"),D("2")])
    assert e.kept and e.minimum<D(100000) and e.guarded
    f = trial(D(80000),[ONE]*12)
    assert not f.full and f.end==START and f.paid==10 and f.profit==ZERO
    assert indexed(D(44000),[D("1.5")],12)==(False,False)
    assert indexed(D(45320),[D("1.5")],12)==(True,True)
    assert all(safe_number(x) is None for x in ("","NaN","-99.99","-999","-100"))
    assert all(safe_number(x,True) is None for x in ("0","1.1","-2"))
    fake=dict(labels=LABELS, months=[200001,200002], returns=[list(map(D,range(32))),None])
    assert form_series(fake,"both","value")==[D("1.23"),None]
    assert form_series(fake,"small","growth")==[D("1.03"),None]
    assert form_series(fake,"big","weak")==[D("1.28"),None]
    assert form_series(fake,"both","mix")==[D("1.155"),None]
def main():
    assert __debug__ and sys.version_info[:2]==(3,12)
    run = now()
    invented()
    if sys.argv[1]=="test":
        print("Invented paths and reader tests passed")
        return
    seal=load("Seal.json")
    assert all(sha((HERE/f).read_bytes())==h for f,h in seal["files"].items())
    if sys.argv[1]=="check":
        receipt=load("Receipt.json")
        assert all(sha((HERE/f).read_bytes())==h for f,h in receipt["outputs"].items())
        for k,cell in load("Drawdown.json").items():
            assert cell["unimpaired"] + cell["retained_after_dip"]==cell["retained"]
            assert cell["joint"]==cell["ceiling_ge_target"]
            assert cell["full_but_depleted"]+cell["retained"]==cell["full"]
            assert cell["zero"]+cell["only_zero_possible"]+cell["positive_caps"]==cell["n"]
        print("Seals, synthetic paths, output hashes and retained balances checked")
        return
    raw,facts=archive(Path(sys.argv[1]))
    totals, risks, counts = study(raw)
    dump("Result.json",totals)
    dump("Drawdown.json",risks)
    result={p:sha((HERE/p).read_bytes()) for p in ("Result.json","Drawdown.json","Seal.json")}
    if not (HERE/"Receipt.json").exists():
        dump("Receipt.json",dict(start_utc=run,end_utc=now(),outputs=result,counts=dict(counts),**facts))
    print(len(totals),len(risks),dict(counts),facts)
if __name__=="__main__":
    main()
