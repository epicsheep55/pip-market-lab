"""Read only the completed, keyless public sample. No new screens or price lookups."""
from pathlib import Path
from hashlib import sha256
from collections import Counter
import sys,json,runpy
HERE=Path(__file__).resolve().parent
FIX=HERE.parents[1]
ONE=HERE/'one'
def need(v):
    if not v:raise ValueError('evidence mismatch')
def pack(x):
    return (json.dumps(x,ensure_ascii=True,indent=1,sort_keys=True,allow_nan=False)+'\n').encode('ascii')
def emit(name,encoded):
    file=HERE/name
    if sys.argv[1]=='seal':
        with file.open('xb')as f:f.write(encoded)
    need(file.read_bytes()==encoded)
def read_helper(path):
    return runpy.run_path(str(FIX/path))
def digest(raw):return sha256(raw).hexdigest()
def inputs():
    original=json.loads((HERE/'Preflight.json').read_bytes())
    need(original['offline_pass'] is True and len(original['cases'])==22)
    need(digest((HERE/'release.py').read_bytes())==original['release']['code']=='4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897')
    need(original['release']['plan']==digest((HERE/'Registered.md').read_bytes()))
    names=['Research','Round1','Round2','Round3','Detail','Observations']
    raw={k+'.json':(ONE/(k+'.json')).read_bytes() for k in names}
    hashes={k:digest(v) for k,v in raw.items()}
    return raw,hashes,original['release']
def inspect():
    raw,hashes,release=inputs()
    seals=json.loads((HERE/'Seals.json').read_bytes())
    need(hashes==seals)
    obs=raw['Observations.json']; detail=json.loads(raw['Detail.json'])
    m1=read_helper('evidence50/field/second.py')
    official=m1['calculate'](obs)
    result=m1['canonical'](official)
    r=read_helper('dataset/binding/reader.py')['check'](raw,release,seals=seals)
    a=read_helper('dataset/audit/audit.py')['check'](json.loads(obs)['cycles'],detail['details'],detail['requests'])
    print('identity',r.get('ok'),r.get('complete'),r.get('errors'),'timing',a.get('ok'),a.get('complete'),a.get('errors'),a.get('unknown'))
    print('blocked',detail['halt'],'denominators',official['assigned'],'breaches',official['breaches'])
    print('reasons',dict(Counter(d['reason'] for d in detail['diagnostics'])))
    print('provider counts',detail['counts'],detail['statuses'],detail['guard'],detail['problems'])
    print('matched',digest(result))
    need(r['ok'] and a['ok'] and not official['breaches'] and not detail['authorization'])
    need(official['market']==[1,4] and official['fresh_sales']==[0,100] and not official['credit_added'])
    emit('Neutral.json',result)
    emit('Checks.json',pack(dict(timing=a,binding=r)))
if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    if sys.argv[1]=='pin':
        _,hashes,_=inputs()
        with (HERE/'Seals.json').open('xb') as f:f.write(pack(hashes))
        print(json.dumps(hashes))
    else:inspect()
