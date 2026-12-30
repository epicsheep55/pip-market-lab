"""Secondary timing diagnosis only. Reuse the primary rule and original pins."""
from pathlib import Path
import sys,datetime,csv,io,json
sys.path.insert(0,str(Path(__file__).resolve().parent))
from inputs import HERE,check,archive,sha,read
from study import pins,ALLOWED,RECORD,stable,encode
from model import Purse,COSTS,MODES,M_HEADER,O_HEADER
from agreement import SCORE,OTHER
FOLDER=HERE/'rolling'
def store(name,data):
    p=FOLDER/name
    check(p.resolve()==p and p.parent==FOLDER,'location')
    if not p.exists():
        with p.open('xb')as f:f.write(data)
    check(read(p)==data,'changed '+name)
    return sha(data)
def deps():
    p=json.loads(read(HERE/'Score.json',SCORE))
    check(json.loads(read(RECORD,p['lead']))['files']==pins(),'source')
    read(HERE/'independent'/'Receipt.json',OTHER)
    return {k:sha(read(HERE/k))for k in ('Agreement.json','Followup.md','roll.py','agreement.py','Lead.json','Score.json')}
def serialize(columns):
    out=io.StringIO()
    csv.writer(out,lineterminator='\n').writerow(columns)
    return out
def score(pin):
    seal=json.loads(read(FOLDER/'Seal.json',pin))
    check(deps()==seal['deps'],'method')
    seq,source=archive(ALLOWED)
    a,b=serialize(M_HEADER),serialize(O_HEADER)
    ca,cb=csv.writer(a,lineterminator='\n'),csv.writer(b,lineterminator='\n')
    n=0;orders=0
    for k in range(67):
        for policy in ('Gate','Mix','Index'):
            for cost in COSTS:
                for mode in MODES:
                    purse=Purse(seq[k].ym,policy,cost,mode).run(seq[k:k+12])
                    ca.writerows(purse.months)
                    cb.writerows(purse.orders)
                    n+=1;orders+=len(purse.orders)
    check(n==804 and deps()==seal['deps'],'scope')
    files={f:store(f,d.getvalue().encode('ascii'))for f,d in [('Months.csv',a),('Orders.csv',b)]}
    print('followup',store('Receipt.json',encode(dict(seal=pin,files=files,source=source,scenarios=n,orders=orders,months=n*12))),n,orders)
if __name__=='__main__':
    check(sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,'3.12')
    if sys.argv[1:]==['seal']:
        FOLDER.mkdir(exist_ok=False)
        print('sealed',store('Seal.json',encode(dict(deps=deps(),utc=datetime.datetime.now(datetime.timezone.utc).isoformat()))))
    elif len(sys.argv)==3 and sys.argv[1]=='score':score(sys.argv[2])
    else:raise SystemExit('seal | score FOLLOWUP_SEAL')
