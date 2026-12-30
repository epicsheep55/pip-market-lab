"""R2 verification from manual SEC observations and the underlying local records."""
from calendar import monthrange
import csv
from fractions import Fraction as F
from hashlib import sha256
from itertools import accumulate
import json
from math import prod
from pathlib import Path
import sys
from datetime import date

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
HASHES = {}
P = F(40000)
D = F(4000)
HALF = F(1,20000)
SYMS = ("MSTY","NVDY","YMAX","SPYI")

# All values are expressed in basis points. The identifiers and dates are
# from the SEC report, and the order in each tuple is B.5 month 1, 2, 3.
SEC_MONTHS = {
    "MSTY":[("000114554925023149","2025-01-31",3256,-1466,1032),
            ("000114554925044370","2025-04-30",-1874,835,2858),
            ("000089418925009733","2025-07-31",-263,1022,-91),
            ("000089418925020083","2025-10-31",-1507,-316,-1497)],
    "NVDY":[("000114554924019734","2024-01-31",818,702,1314),
            ("000114554924039877","2024-04-30",2465,999,-437),
            ("000114554924062239","2024-07-31",1683,1132,-54),
            ("000114554924083387","2024-10-31",82,67,831),
            ("000114554925023134","2025-01-31",558,-307,-1326),
            ("000114554925044352","2025-04-30",610,-1119,-220),
            ("000089418925009713","2025-07-31",1929,1333,1012),
            ("000089418925020067","2025-10-31",38,488,725)],
    "YMAX":[("000200032425001348","2025-01-31",1170,-234,245),
            ("000200032425002197","2025-04-30",-621,-644,366),
            ("000200032425003755","2025-07-31",892,726,391),
            ("000200032425004850","2025-10-31",-199,445,87)]
}
SEC_EXTRA = [
    ("NVDY","2023-10-31",6,7174,"H24"),
    ("MSTY","2024-10-31",6,4111,"H25"),("NVDY","2024-10-31",6,-1836,"H25"),
    ("YMAX","2024-10-31",6,165,"H25"),("NVDY","2023-12-31",12,11587,"N26"),
    ("NVDY","2023-12-31",3,5511,"N26"),("NVDY","2024-12-31",3,-1827,"N26"),
    ("MSTY","2025-03-31",3,3800,"M26"),("MSTY","2025-09-30",3,-4670,"M26"),
    ("YMAX","2025-03-31",3,2110,"Y26"),("YMAX","2024-12-31",3,-1010,"Y26")
]
# Separate manual check of the 51 plotted dollar readings in the SEC R2
# tables, in calendar order through October 2025. The first level is needed
# to calculate the first of the 48 comparative monthly changes.
SEC_LEVELS = {
    "MSTY":[28830,38171,32649,35957,29135,31638,40681,39559,43660,43265,36765,35583,30256],
    "NVDY":[12188,13185,14110,15965,19899,21887,20931,24456,27383,27066,27300,27486,29823,
            31424,30485,26516,27951,24894,24347,29073,32917,36112,36396,38172,40836],
    "YMAX":[11511,12858,12557,12865,12066,11289,11702,12745,13670,14205,13921,14541,14667]
}


def read(name):
    p = ROOT/name
    HASHES[name] = sha256(p.read_bytes()).hexdigest()
    with p.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def shift(year_month,k):
    y,m = map(int,year_month[:7].split("-"))
    y,m = divmod(y*12+m-1+k,12)
    return f"{y:04d}-{m+1:02d}"


def end(year_month):
    y,m = map(int,year_month[:7].split("-"))
    return date(y,m,monthrange(y,m)[1]).isoformat()


def period(entry,n):
    return [shift(entry,i) for i in range(1,n+1)]


def data():
    source = {s:{} for s in SYMS}
    rows = read("cash/MstyAlternative.csv")+read("filings/NvdyAlternative.csv")+read("control/YmaxAlternative.csv")
    assert len(rows) == 48
    for s,quarters in SEC_MONTHS.items():
        for accession,close,*bps in quarters:
            key = None
            for i,x in enumerate(bps):
                m = shift(close,i-2)
                assert m not in source[s]
                source[s][m] = 1+F(x,10000)
                r, = [r for r in rows if r["ticker"]==s and r["date"]==end(m)]
                assert F(r["total_return_pct"]) == F(x,100), (r,accession)
                if key is None:
                    key = r["source"]
                assert key == r["source"]
    for r in read("filings/returns.csv")+read("control/returns.csv"):
        s,m = r["ticker"],r["date"][:7]
        assert m not in source[s]
        source[s][m] = 1+F(r["total_return_pct"])/100
    for s in SYMS:
        t = sorted(source[s])
        assert t[-1]=="2026-04" and t == period(shift(t[0],-1),len(t))
    extra = read("SupplementPeriods.csv")
    assert sorted((r["ticker"],r["entry"],int(r["months"]),F(r["printed_pct"])*100,r["source"])
                  for r in extra) == sorted(SEC_EXTRA)
    levels = {s:{} for s in SYMS}
    for r in read("Growth.csv"):
        for s in SYMS[:3]:
            if r[s]:
                levels[s][r["month"]]=F(r[s])
    for s,observations in SEC_LEVELS.items():
        for i,printed in enumerate(reversed(observations)):
            assert levels[s][shift("2025-10",-i)]==printed
        assert len(levels[s])==len(observations)
    return source,levels


def chart_range(levels,s,m):
    x,y = levels[s][shift(m,-1)],levels[s][m]
    return (2*y-1)/(2*x+1),y/x,(2*y+1)/(2*x-1)


def cases(source,levels):
    variants = {name:{s:{} for s in SYMS} for name in ("annual","NPORT","higher","wide")}
    delta = {}
    for s in SYMS:
        for m,r in source[s].items():
            if m in levels[s]:
                lo,q,hi = chart_range(levels,s,m)
                delta[f"{s} {m}"] = dict(nport=(r-1)*100,chart=(q-1)*100,
                    diff_points=(r-q)*100,abs_bp=abs((r-q)*10000),
                    rounding_overlap=(lo<=r+HALF and r-HALF<=hi))
            else:
                q,hi = r,r+HALF
            variants["annual"][s][m] = q
            variants["NPORT"][s][m] = r
            variants["higher"][s][m] = max(q,r)
            variants["wide"][s][m] = max(hi,r+HALF)
    assert len(delta)==48
    return variants,delta


def period_results(source,levels):
    printed = [(s,e,n,1+F(x,10000),id_) for s,e,n,x,id_ in SEC_EXTRA]
    for row in read("filings/highlights.csv"):
        s = row["ticker"]
        if row["end"]=="2024-10-31" and s!="NVDY":
            continue
        entry = end(shift(row["start"],-1))
        n = 6 if row["end"]=="2026-04-30" else 12
        assert end(shift(entry,n)) == row["end"]
        printed.append((s,entry,n,1+F(row["total_return_pct"])/100,row["source"]))
    for s,bp in zip(SYMS,[-4177,2791,643,1660]):
        printed.append((s,"2024-12-31",12,1+F(bp,10000),"calendar"))
    printed.append(("SPYI","2025-12-31",4,1+F(397,10000),"issuer"))
    printed.extend((s,"2025-04-30",6,None,"no printed comparator") for s in SYMS[:3])
    results = {}
    for s,entry,n,target,code in printed:
        months = period(entry,n)
        direct = [source[s][m] for m in months]
        # Each continuous stretch of the chart telescopes. Only the two ends
        # of that stretch have rounding uncertainty after cancellation.
        graph = [m for m in months if m in levels[s]]
        tail = [source[s][m] for m in months if m not in levels[s]]
        assert graph == months[:len(graph)]
        field = {}
        for y in (-1,0,1):
            if graph:
                left,right = levels[s][entry[:7]],levels[s][graph[-1]]
                chartfactor=(2*right+y)/(2*left-y)
            else:
                chartfactor=F(1)
            field["nport"+str(y)] = prod(x+y*HALF for x in direct)
            field["chart"+str(y)] = chartfactor*prod(x+y*HALF for x in tail)
        out = {k:(x-1)*100 for k,x in field.items()}
        out.update(printed=(target-1)*100 if target is not None else None,
                   source=code,entry=entry,months=n,ticker=s)
        for series in ("nport","chart"):
            lo,mid,hi = [field[series+str(y)] for y in (-1,0,1)]
            out[series+"_covers_print"] = lo<=target<=hi if target is not None else None
            out[series+"_overlap"] = lo<=target+HALF and hi>=target-HALF if target is not None else None
            out[series+"_delta_bp"] = (mid-target)*10000 if target is not None else None
        results[f"{s} {entry[:7]} {n}"]=out
    return results


def assess(months,factors,bps=0,guard=False):
    """Charge entry and eventual liquidation once in present-value units.

    A draw on the current close removes an equivalent fraction of the starting
    asset. Guarded payments sell only the value exceeding the floor.
    """
    assert len(factors) == len(months) and min(factors)>0
    capital = P*F(10000-bps,10000+bps)
    growth = list(accumulate(factors,lambda x,y:x*y))
    sold = F(0)
    rows = []
    prev = capital
    weights = F(0)
    for m,f,g in zip(months,factors,growth):
        before = (capital-sold)*g
        weights += 1/g
        assert before == prev*f
        normalized = min(D/g, max(F(0),capital-sold-(P/g if guard else 0)))
        sold += normalized
        paid = normalized*g
        prev = (capital-sold)*g
        assert 0<=paid<=D and prev>=0 and prev+paid==before
        if not guard:
            assert sold == min(capital,D*weights)
        ceiling = (capital-P/g)/weights
        rows.append(dict(month=m,factor=f,return_pct=(f-1)*100,before=before,paid=paid,
            after=prev,untouched=capital*g,flat_maximum=ceiling))
    bottleneck = min(rows,key=lambda r:r["flat_maximum"])
    low = min(rows,key=lambda r:r["after"])
    return dict(rows=rows,paid=sum(r["paid"] for r in rows),full=sum(r["paid"]==D for r in rows),
        first_gap=next((r["month"] for r in rows if r["paid"]<D),None),
        first_breach=next((r["month"] for r in rows if r["after"]<P),None),
        no_draw=rows[-1]["untouched"],final=prev,low=low["after"],low_month=low["month"],
        flat_ceiling=bottleneck["flat_maximum"],flat_month=bottleneck["month"],
        exact_ceiling=str(bottleneck["flat_maximum"]),ceiling_cents=F((100*bottleneck["flat_maximum"])//1,100),
        annual_pct=(growth[-1]-1)*100)


def run():
    assert sys.version_info[:2] == (3,12)
    source,levels = data()
    options,differences = cases(source,levels)
    snapshots = period_results(source,levels)
    switches,sales,starts = {},{},{}
    for variant,funds in options.items():
        for n in (12,16):
            months = period("2024-12",n)
            offers = [{s:funds[s][m] for s in SYMS}|{"USD":F(1)} for m in months]
            winners = [max(row,key=row.get) for row in offers]
            path = assess(months,[max(row.values()) for row in offers])
            for row,s in zip(path["rows"],winners):
                row["winner"] = s
            switches[f"{variant} {n}"] = path
        for entry,n in (("2023-10",12),("2023-10",16),("2023-10",24),("2024-10",12)):
            months = period(entry,n)
            for bps in (0,10,50):
                for floor in (False,True):
                    path = assess(months,[funds["NVDY"][m] for m in months],bps,floor)
                    sales[f"{variant} {entry} {n} {bps} {int(floor)}"] = path
        for n in (12,16):
            for k in range(25-n):
                entry = shift("2023-10",k)
                months = period(entry,n)
                path = assess(months,[funds["NVDY"][m] for m in months],10)
                starts[f"{variant} {entry} {n}"] = {k:v for k,v in path.items() if k!="rows"}
    return dict(inputs=HASHES,sec_nports=SEC_MONTHS,sec_supplement=SEC_EXTRA,
        changes=differences,periods=snapshots,switches=switches,sales=sales,starts=starts)


if __name__ == "__main__":
    result = run()
    payload = json.dumps(result,indent=2,default=lambda x:round(float(x),12))+"\n"
    (HERE/"R2Rebuilt.json").write_text(payload,encoding="utf-8")
    print(len(result["changes"]),"early observations,",len(result["periods"]),"periods.")
    print("Disjoint monthly rounding intervals",sum(not p["rounding_overlap"] for p in result["changes"].values()))
    for k,path in result["switches"].items():
        print(k,*(round(float(path[f]),5) for f in ["no_draw","final","flat_ceiling","low"]),
              path["first_breach"],path["exact_ceiling"])
    for name in ("NPORT","wide"):
        for n in (12,16):
            a = [x for k,x in result["starts"].items() if k.startswith(name+" ") and k.endswith(" "+str(n))]
            print(name,n,len(a),sum(x["full"]==n for x in a),sum(x["full"]==n and x["final"]>=P for x in a),
                  sum(x["full"]==n and x["low"]>=P for x in a))
