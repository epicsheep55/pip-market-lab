"""Post-check the overlap between raw zero activity and rejected clocks. No additional thresholds."""
from collections import Counter
from decimal import Decimal as D
import csv
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'v2'))
import independent as z

def run():
    z.require(z.freeze()=='e8b1f00d189824c4ad14f5f7719228f8c9dedb8417453e2e05db3524a7a191f7','reader')
    path=z.OUT/'Independent.json'
    z.require(z.sha(path)=='f636d186bd513d403e1b8d1a7751e9b29d660f49fa2ff1e31709672052138fb3','audit')
    report=json.loads(path.read_bytes())
    with (z.OUT/'Rejected.csv').open(encoding='ascii') as f:
        bad={(r["group"],r["symbol"],int(r["open_ms"])):r["reason"] for r in csv.DictReader(f)}
    lines=[]
    summary={}
    for group in z.TICKERS:
        c=Counter()
        zcount=0
        for symbol,month,p,h,ck in z.profiles(group):
            if p is None:continue
            for t,u,n,row in z.unpack(p,h,ck):
                zeros=(int(n==0),int(D(row[5].decode())==0),int(D(row[7].decode())==0))
                if not any(zeros):continue
                label=bad[group,symbol,t]
                c[label]+=1
                zcount+=zeros[0]
                lines.append((group,symbol,t,u,label,*zeros))
        z.require(zcount==report['archives'][group]['records']['zero_count_rows'],'manifest zero count')
        summary[group]=c
    digest=z.table('ZeroRows.csv',['group','symbol','open_ms','close_ms','rejected_as','zero_trades','zero_base','zero_quote'],lines)
    print(summary,digest)
if __name__=='__main__':run()
