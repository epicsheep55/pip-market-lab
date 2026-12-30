"""Post-study fee sensitivity on fixed public prices, with no new selections."""
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
from decimal import Decimal
from itertools import product
import json,csv,io

ZIP='fe28ce802de47a49ea9ac7988590588dcb24ba9a6d4f4e5e3b12324b466fd7f9'
TAPE='bebeb0e69c796f0bb0cc95e0f372d4adeb808f8673146d575aa2eb77e8fa0e2c'
HERE=Path(__file__).resolve().parent
PUB=HERE.parents[3]/'outputs'/'Pip-Leap' if HERE.name=='handoffs' else HERE.parent
P=723662
def check(b):
    if not b:raise ValueError('Unexpected data')
def compute():
    kit=PUB/'Time'/'Time-kit.zip'
    check(kit.is_file() and kit.resolve()==kit and sha256(kit.read_bytes()).hexdigest()==ZIP)
    with ZipFile(kit)as z:
        b=z.read('Windows.json')
    check(sha256(b).hexdigest()==TAPE)
    days=json.loads(b)
    q=[d for d in days if d['cases'][0]['possible']]
    check(len(days)==815 and len(q)==19 and all(len(set(c['possible']for c in d['cases']))==1 for d in days))
    rows=[]
    for key,fee in product(('long','short'),(0,5000,50000)):
        records=[]
        for x in q:
            lot=(P*10**11)//x['open']
            rate=x['final' if key=='long' else 'short']
            gross=lot*rate//10**11
            raw=x['cases'][1][key]
            check(not raw['triggered'] and gross==raw['received'])
            change=Decimal(gross-P)/1000000-Decimal(2*fee*x['final'])/(10**17)
            records.append((change,x['date']))
        best,date=max(records)
        net=sum(v for v,d in records)
        rows.append([key,fee,len(q),sum(v>0 for v,d in records),date,best,net,net-best])
    out=io.StringIO(newline='')
    w=csv.writer(out,lineterminator='\n')
    w.writerow(['horizon','lamports_per_leg','fixed_starts','positive','best_day','best_usd','sum_usd','sum_without_best_usd'])
    w.writerows(rows)
    return out.getvalue().encode()
if __name__=='__main__':
    result=compute()
    if HERE.name!='handoffs':check(result==(HERE/'Fees.csv').read_bytes())
    print(result.decode())
