from pathlib import Path
import sys
import os
import io
os.chdir(Path(__file__).resolve().parents[2])
from pathlib import Path
import json,re,hashlib,csv,io
from urllib.parse import unquote
D=Path('runs/20261228T0426')
LAB=Path.cwd().resolve()
def ensure(ok):
    if not ok:raise ValueError("invalid handoff input")
def sha(p):
    ensure(p.resolve().is_relative_to(LAB) and p.resolve()==LAB/p and p.is_file())
    return hashlib.sha256(p.read_bytes()).hexdigest()
def bytes_for(p,raw):
    ensure(p.parent==D and p.resolve()==LAB/p)
    if not p.exists():
        with p.open('xb')as f:f.write(raw)
    ensure(p.read_bytes()==raw)
    return sha(p)
def num(k):return int(k.split('-')[1])
def links(s):
    return [unquote(v.split('#')[0]) for v in re.findall(r'\]\(work/pip-lab-v1/([^\)]+)\)',s)]
def read():
    master={};digests=[]
    for n in range(1,61):
        p=Path('ops')/f'decision-{n:03d}.json'
        digests.append(sha(p))
        d=json.loads(p.read_bytes())
        for k,msg in d['extra'].items():
            if not 59<=num(k)<=100:continue
            ensure(k not in master)
            master[k]={'assigned':n,'goal':msg}
        for k,msg in d['closed'].items():
            if not 59<=num(k)<=100:continue
            ensure(k in master and 'closed'not in master[k])
            master[k].update(closed=n,evidence=links(msg),text=msg)
    ensure(set(master)=={'PIP-'+str(i)for i in range(59,101)})
    ensure(sum('closed'in v for v in master.values())==30)
    return dict(sorted(master.items(),key=lambda a:num(a[0]))),digests
open_methods={60:'day',62:'quote_lots',70:'screen_size',71:'day_view',78:'first_cost',80:'direct_hour',82:'approval_path',83:'direct_gate',84:'after_view',90:'repeat_cost',91:'quote_gaps',92:'sale_readings'}
second={63:2,65:2,66:2,72:2,73:2,79:2,81:2,85:2,86:2}
labels="""Sharing eight dollars across position slots
A day of measured public reviews
Which markets are supported by the selected venue
Later prices at the original token quantity
Coverage and costs in a historical pool sample
The price at a fixed exit time
Why the historical purchase failed the initial checks
An earlier historical sample with an unpriced exit
Purchase limits under different deposit assumptions
A visual replay of one historical case
The effect of a different deposit schedule
Where quotes apply to the modeled purchase size
Daily decision and price reports
An older second price and the request for a newer one
Installation and verification of the time check
Dated setup evidence in the research desk
Gaps when the installation changed
Several explanations for a different simulated balance
First test of clearer refusal messages
First purchase costs on approved public reviews
Possible extra charges on a first purchase
Direct prices one hour apart
Separating incompatible evidence from a refusal explanation
All approvals followed at two set delays
Direct USDC pool access and missing evidence
Price and quantity reports after approvals
Rejecting inconsistent reserve and holder evidence
Assigning earlier setup expenses to the first use
Recovery of discovery checks after repeat observations
How much the route description can prove
Recovering from an incomplete final record
One deposit reused across hourly tests
Why later quotes can be absent
Missing information about recent sales
Delayed signals and the risk of losing warnings
Attributing a simulated instruction to an account
Three historical price series
Recovery and breakout compared with cash
Sensitivity to repeating the same months
A visual comparison of the two strategies
Price movement and charges on identical trades
What happened when smaller orders restored buying power""".splitlines()
def csvdata(headers,rows):
    buf=io.StringIO(newline='')
    w=csv.writer(buf,lineterminator='\n')
    w.writerow(headers.split(','))
    w.writerows(rows)
    return buf.getvalue().encode('utf8')
def evidence(master):
    rows=[]
    ensure(len(labels)==42 and set(open_methods)=={num(k)for k,x in master.items()if 'closed'not in x})
    for k,x in master.items():
        i=num(k)
        if 'closed'in x:
            paths=x['evidence']
            a=paths[0];b=paths[second.get(i,1)]
            ensure(a!=b)
            status='closed'
        else:
            a=open_methods[i]+'/Plan.md'
            b=''
            status='open'
        rows.append((k,status,labels[i-59],a,sha(Path(a)),b,sha(Path(b))if b else ''))
    return csvdata('id,status,description,path,sha256,check,check_sha256',rows)

def people(master):
    items=(D/'Selected.txt').read_text(encoding='utf8').strip().splitlines()
    rows=[]
    for line in items:
        name,role,ref,path=line.split('|')
        k='PIP-'+ref
        ensure(k in master and (name=='/root')==(role=='Operator'))
        v=(name,role,k,path,sha(Path(path)))
        ensure(v not in rows)
        rows.append(v)
    print(len(rows),'contributions',len({v[0]for v in rows}),'owner paths',len({v[2]for v in rows}),'tasks')
    return csvdata('owner,role,task,path,sha256',rows)
def run():
    master,receipts=read()
    e=evidence(master);c=people(master)
    src={name:sha(D/name)for name in ('Plan.md','Selected.txt','compile_record.py')}
    h=bytes_for(D/'Evidence.csv',e)
    j=bytes_for(D/'Contributions.csv',c)
    p={'evidence':h,'selected':j,'inputs':src,'board':receipts,'timeline':{k:[v['assigned'],v.get('closed')]for k,v in master.items()}}
    print(h,j,bytes_for(D/'Record.json',(json.dumps(p,indent=2)+'\n').encode()))
if __name__=='__main__':run()
