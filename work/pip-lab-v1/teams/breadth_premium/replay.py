"""Run with python -I -B -S replay.py check. No network or trading dependencies."""
import csv
from datetime import UTC,datetime
import io
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from source import ROOT,require,read_all,digest
from ledger import run

PROGRAM = ['Plan.md','Freeze.json','source.py','ledger.py','test.py','replay.py']
INPUTS = '5e624d50fdd69ad2cfd2dfacfc7de070e47f03a7bc59fe4af27fc721739afafb'


def pack(data):
    return (json.dumps(data,indent=2,sort_keys=True,allow_nan=False)+'\n').encode('ascii')


def table(records):
    out = io.StringIO(newline='')
    w = csv.DictWriter(out,fieldnames=list(records[0]),lineterminator='\n')
    w.writeheader()
    w.writerows(records)
    return out.getvalue().encode('ascii')


def write_or_check(name,b,generate):
    p = ROOT/name
    if generate and not p.exists():
        with p.open('xb') as f:
            f.write(b)
    require(p.read_bytes()==b,'changed '+name)


def main(action):
    require(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,'Python 3.12 -B')
    require(action in ('seal','run','check'),'action')
    hashes = {name:digest((ROOT/name).read_bytes()) for name in PROGRAM}
    require(hashes['Plan.md']==json.loads((ROOT/'Freeze.json').read_bytes())['sha256']
            =='c5924ac0f6544d178d1b5807bf97a1228f8a0807cc70a1cf95881b8ed08a65aa','protocol')
    seal = ROOT/'Sealed.json'
    if action=='seal':
        require(not seal.exists() and not (ROOT/'Accounts.csv').exists(),'already sealed')
        write_or_check('Sealed.json',pack(dict(utc=datetime.now(UTC).isoformat(),hashes=hashes)),True)
        print('seal',digest(seal.read_bytes()))
        return
    require(json.loads(seal.read_bytes())['hashes']==hashes,'code changed')
    tapes,meta = read_all()
    require(meta['monthly_archive_and_proof_pin']==INPUTS,'archive changed')
    files = {'Source.json':pack(meta)}
    data = run(tapes)
    files.update({k+'.csv':table(v) for k,v in data.items()})
    for key,b in files.items():
        write_or_check(key,b,action=='run')
    receipt = dict(files={k:digest(b) for k,b in files.items()},rows={k:len(v) for k,v in data.items()},
                   seal=digest(seal.read_bytes()))
    write_or_check('Receipt.json',pack(receipt),action=='run')
    print(action,receipt['rows'])


if __name__=='__main__':
    main(*sys.argv[1:])
