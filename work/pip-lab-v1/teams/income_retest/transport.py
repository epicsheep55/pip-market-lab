"""Preserve both dates of an upstream prose-only clarification. No price or strategy change."""
from pathlib import Path
from hashlib import sha256
from datetime import UTC,datetime
import sys,json
ROOT=Path(__file__).resolve().parent
def h(b): return sha256(b).hexdigest()
def read(path): return (ROOT/path).read_bytes()
def write(path,data):
    p=ROOT/path
    if p.exists(): assert read(path)==data
    else: p.write_bytes(data)
def save():
    name='../../venue_public/Plan.md'
    repo='../../venue_public/Freeze.json'
    old=json.loads(read('Protocol.json'))['sha256']
    new=json.loads(read(repo))['files']['Plan.md']
    body=read(name)
    assert h(body)==new=='70b19de9599b604a1545f94c5962b6402a5fa94241a33cdfbff4e056871516fd'
    rows=body.splitlines(keepends=True)
    matches=[i for i,x in enumerate(rows) if x.startswith(b'Before collection the independent reader requested two clarifications.')]
    assert len(matches)==1
    i=matches[0]
    assert not rows[i+1].strip()
    prior=b''.join(rows[:i]+rows[i+2:])
    assert h(prior)==old[name]
    for f,sha in old.items():
        if f!=name: assert h(read(f))==sha
    write('ArchivePlanOriginal.txt',prior)
    write('TransportChange.txt',rows[i])
    files=[*old,'Protocol.json',repo,'ArchivePlanOriginal.txt','TransportChange.txt','transport.py','Freeze.json','ReviewSeal.json','RankSeal.json']
    for src in ['seal.py','study.py','rank_check.py','reconcile.py']:
        original=read(src)
        assert original.count(b'Protocol.json')==(2 if src=='seal.py' else 1)
        target=original.replace(b'Protocol.json',b'Transport.json',1)
        if src=='reconcile.py':
            assert target.count(b"'Frozen.json'")==1
            target=target.replace(b"'Frozen.json'",b"'Transport.json'")
        dst=src.replace('.py','_transport.py')
        write(dst,target)
        files.extend([src,dst])
    pin=dict(utc=datetime.now(UTC).isoformat(),explanation='Original archive reference recovered byte-for-byte. Only receipt names changed in launchers.',sha256={f:h(read(f)) for f in files})
    with (ROOT/'Transport.json').open('x',encoding='ascii',newline='\n') as f:
        json.dump(pin,f,indent=2)
        f.write('\n')
    print('original',old[name],'updated',new,'verification',h(read('Transport.json')))
if __name__=='__main__': save()
