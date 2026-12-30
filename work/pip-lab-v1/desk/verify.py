"""Portable Round 1 reconstruction. Run from the extracted directory using Python 3.12."""
import hashlib,sys,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
PIN="a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0"
def verify():
    index=HERE/'SHA256SUMS'
    names=set()
    for line in index.read_text(encoding='ascii').splitlines():
        digest,rel=line.split('  ',1)
        p=HERE/rel
        if not (rel not in names and p.resolve()==p and p.is_relative_to(HERE) and p.is_file()
                and hashlib.sha256(p.read_bytes()).hexdigest()==digest):raise ValueError('Mismatch in kit')
        names.add(rel)
    if names!={p.relative_to(HERE).as_posix()for p in HERE.rglob('*')if p.is_file()and p!=index and '__pycache__'not in p.parts}:raise ValueError('Inventory mismatch')
    sys.path.insert(0,str(HERE/'engine'))
    import race as r
    spec=r.proof(PIN)
    run=HERE/'run01'
    rec=json.loads(r.get(run/'receipt.json'))
    records=sorted(rec['records'],key=lambda q:q['worker'])
    r.ok(rec['plan']==PIN and [q['worker']for q in records]==list(range(1,13)))
    count=0
    for worker in records:
        arm=worker['worker']
        source=r.get(run/f'arm-{arm:02}.json')
        r.ok(worker['sha']==r.sha(source))
        books={}
        for name,s in spec['sources'].items():
            books[name]=r.solo(name,arm,s['json'],s['jsonl'])
        r.ok(source==r.canon(dict(plan=PIN,arm=arm,books=books)),f'Replay differs for rule {arm}')
        count+=sum(len(p['trades'])for b in books.values()for p in b['outcomes'])
    allcases=r.summary(run,PIN)
    r.ok(len(allcases)==216 and r.canon(allcases)==r.get(run/'outcomes.json'))
    r.ok(r.sha(r.canon(allcases))==rec['digest'])
    r.ok(count==18269 and sum(p['net']is None for p in allcases)==26)
    print('Matched 12 rules, 216 paths, 18269 closed rows, 26 unresolved paths.')
    print('Results SHA-256',rec['digest'])
if __name__=='__main__':verify()
