"""Exploratory concentration check for reported groups."""
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from rebuild import archive, section, load, dump, sha, now, ZipFile
from ledger import GROUPS,mid
def count(path):
    data,_=archive(path)
    with ZipFile(path) as z:
        lines=[s.strip() for s in z.read(z.namelist()[0]).decode("latin-1").splitlines()]
    table=section(lines,"Number of Firms in Portfolios",True)
    out={}
    for size in ["small","big","both"]:
        for strategy,corner in GROUPS.items():
            ind=[i for i,k in enumerate(data["labels"]) if
                 (size=="both" or k[0]==size) and (corner is None or k[1:]==corner)]
            for label,left,right in [("firms",196307,202610),("firms_jan2016_june2026",201601,202606)]:
                c=[sum(row[i] for i in ind) for row,date in zip(table,data["months"],strict=True)
                   if left<=date<=right]
                stats=dict(n=len(c),minimum=int(min(c)),median=mid(c),maximum=int(max(c)))
                if size=="both":
                    assert stats==load("../Coverage.json")[label][strategy]
                out[f"{label}/{size}/{strategy}"]=dict(**stats,one=sum(n==1 for n in c),below10=sum(n<10 for n in c))
    return out
if __name__=="__main__":
    assert __debug__ and sys.version_info[:2]==(3,12)
    assert all(sha((HERE/f).read_bytes())==h for f,h in load("CountsSeal.json")["files"].items())
    if sys.argv[1]=="check":
        assert load("CountsReceipt.json")["result"]==sha((HERE/"Counts.json").read_bytes())
        print("Concentration fingerprints checked")
    else:
        start=now()
        result=count(Path(sys.argv[1]))
        dump("Counts.json",result)
        if not (HERE/"CountsReceipt.json").exists():
            dump("CountsReceipt.json",dict(start=start,end=now(),result=sha((HERE/"Counts.json").read_bytes())))
        print({k:v for k,v in result.items() if k.endswith("/value")})
