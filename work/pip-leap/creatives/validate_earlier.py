"""Read only the authorized seven by 25 monthly archives and their SHA256 sidecars."""
from pathlib import Path
from crosscheck import from_buffers,compare
import json,csv,io,hashlib
HERE=Path(__file__).resolve().parent
def fetch(a,stem):
    base=HERE.parents[1]/'pip-eight-evidence'/'macro-archive' if a=='BTC' else HERE.parent/'architecture'/'archive'
    p=base/(stem+'.zip')
    f=base/(stem+'.zip.CHECKSUM')
    if p.resolve()!=p or f.resolve()!=f:raise ValueError('symlink')
    fields=f.read_text(encoding='ascii').strip().split()
    if len(fields)!=2 or fields[1].lstrip('*')!=p.name:raise ValueError(('unexpected checksum record',p.name))
    return p.read_bytes(),fields[0].lower()
def save(name,obj):
    p=HERE/name
    if p.resolve()!=p or p.parent!=HERE:raise ValueError('output path')
    if name.endswith('.csv'):
        file=io.StringIO()
        writer=csv.DictWriter(file,fieldnames=list(obj[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(obj)
        b=file.getvalue().encode('utf8')
    else:
        b=(json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('utf8')
    if p.exists():assert p.read_bytes()==b,'preserve previous result'
    else:
        with p.open('xb') as f:f.write(b)
    return hashlib.sha256(b).hexdigest()
def main():
    engine,checks=from_buffers(fetch)
    assert len(checks)==175
    print('Validated',len(checks),'monthly archives',engine.n,'hours per asset',flush=True)
    summary=[]
    rows=[]
    daily=[]
    for m in ['C04','C02']:
        for case,settings in [('primary',dict(bps=20)),('zero',dict(bps=0)),('ten',dict(bps=10)),('fifty',dict(bps=50)),('no_lag',dict(lag=0)),('low',dict(stop=True)),('adverse',dict(adverse=True))]:
            s,trades,deltas=compare(engine,m,**settings)
            s['case']=case
            summary.append(s)
            rows.extend(dict(model=m,case=case,**t) for t in trades)
            daily.extend(dict(model=m,case=case,day=day,delta=change) for day,change in enumerate(deltas,1))
            print(m,case,s,flush=True)
    files={f:save(f,z) for f,z in [('earlier.json',summary),('earlier-trades.csv',rows),('earlier-daily.csv',daily)]}
    save('earlier-manifest.json',dict(archives=checks,outputs=files,units='micro-USDT',
         warmup='2024-07-01',first='2024-08-01',end_exclusive='2026-08-01',hours=17520,archive_hours=engine.n,
         scripts={k:hashlib.sha256((HERE/k).read_bytes()).hexdigest() for k in ('validate_earlier.py','independent.py','crosscheck.py')}))
if __name__=='__main__':main()
