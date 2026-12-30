"""Union proof and isolated source copy. Does not open an installation."""
from pathlib import Path
from hashlib import sha256
import json,difflib,sys
HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
def need(v):
    if not v:raise ValueError('source mismatch')
def sha(raw):return sha256(raw).hexdigest()
def read(p,h=None):
    need(p.resolve()==p and p.is_relative_to(LAB) and p.is_file() and p.stat().st_size<6_000_000)
    b=p.read_bytes();need(h is None or h==sha(b))
    return b
def emit(p,raw):
    p=HERE/p;need(p.resolve()==p and p.is_relative_to(HERE))
    p.parent.mkdir(exist_ok=True,parents=True)
    if not p.exists():
        with p.open('xb')as f:f.write(raw)
    need(raw==read(p))
def enc(v):return (json.dumps(v,sort_keys=True,indent=2)+'\n').encode()
def build():
    need(sys.version_info[:2]==(3,12)and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    inputs=[('entry_clock/Trial-3.json','entry_clock/boundary3','0fb7893892e0d3537234b1f094945bd8233d3eeb32f0d369352fa7c7b8c56fae'),
            ('pool_proof/v3/Trial.json','pool_proof/v3','003cc51bb4434cd16a8d0826445d2a75e1ab27b785f15a6d6aa81f2ee2a62c62'),
            ('sol_notice/v5/Trial.json','sol_notice/v5','110ed32b87eeb54e4fdd978476cc266c8e25111d959a9e1c33b0bb055bf5c165')]
    allowed=[{'data/feeds.py','tests/test_connected_paths.py','tests/test_feeds.py','tests/test_large_report.py','tests/test_pool_binding.py'},
             {'dashboard/execution_notes.py','live/preflight.py','live/session.py','tests/test_balance_reason.py','tests/test_tracker_note.py'}]
    runner='9f9e653d193e507b4a2f61d7fd34aa426d60e81f7e1bf0c64c698d8d0e4ca351'
    need(not allowed[0]&allowed[1])
    out={};src={};changed=[]
    for j,(name,parent,h) in enumerate(inputs):
        ref=json.loads(read(LAB/name,h))
        files={k:read(LAB/parent/'scratch'/k,v)for k,v in ref.items()}
        read(LAB/parent/'offline.py',runner)
        if j==0:
            src=files;out.update(src);continue
        need(src.keys()<=files.keys())
        delta={k:v for k,v in files.items() if src.get(k)!=v}
        need(set(delta)==allowed[j-1])
        for k,v in delta.items():
            compile(v,k,'exec')
            changed+=difflib.unified_diff(src.get(k,b'').decode().splitlines(True),v.decode().splitlines(True),'a/'+k,'b/'+k)
        out.update(delta)
    need(len(out)==333)
    for p,v in out.items():emit('scratch/'+p,v)
    emit('offline.py',read(LAB/inputs[0][1]/'offline.py',runner))
    diff=''.join(changed).encode()
    emit('Changes.diff',diff)
    m=enc({k:sha(v) for k,v in out.items()})
    emit('Trial.json',m)
    emit('Study.json',enc(dict(man=sha(m),files=len(out),inputs=inputs,changes=[sorted(keys) for keys in allowed],
             difference=sha(diff),runner=runner,plan=sha(read(HERE/'Plan.md')),code=sha(read(HERE/'build.py')))))
    print(len(out),sha(m),sha(diff))
if __name__=='__main__':build()
