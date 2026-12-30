"""Check local release artifacts and bind the owner package without editing earlier receipts."""
import sys,json
from pathlib import Path
from datetime import datetime,UTC
from hashlib import sha256
ROOT=Path(__file__).resolve().parent
def digest(p):return sha256(p.read_bytes()).hexdigest()
def collect():
    assert __debug__ and sys.version_info[:2]==(3,12)
    pkg=ROOT/'Publication.json'
    for name,field in [('ledger/Receipt.json','sha256'),('independent/ReviewReceipt.json','files'),('Transport.json','sha256'),('Source.json','sha256')]:
        p=ROOT/name
        for f,h in json.loads(p.read_text('utf8'))[field].items():
            assert digest(p.parent/f)==h,(name,f)
    assert '104 local references' in (ROOT/'Rerun2.log').read_text('utf8')
    assert 'Receipts replayed 138' in (ROOT/'BoardCheck.log').read_text('utf8')
    all_files={p.relative_to(ROOT).as_posix():digest(p) for p in sorted(ROOT.rglob('*')) if p.is_file() and p!=pkg}
    if pkg.exists(): assert json.loads(pkg.read_text('ascii'))['sha256']==all_files
    else:
        out=dict(utc=datetime.now(UTC).isoformat(),python=sys.version,disposition='Target failed. All estimates conditional. Strict sale endpoints unresolved.',
                 lead='Income Lead',reviewer='Replica',files=len(all_files),sha256=all_files)
        with pkg.open('x',encoding='ascii',newline='\n') as fp:
            json.dump(out,fp,indent=2)
            fp.write('\n')
    print('Bound',len(all_files),'files to',digest(pkg))
if __name__=='__main__': collect()
