"""Write-once seal, synthetic and outcome artifacts for independent review."""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from source import HERE, LAB, digest, require, load, ARCHIVE
from replica import Tape, Book, CASES, MONTH, ORDER
import csv, io, json, re, unittest, datetime
import test_replica, test_source

SEAL=('ReviewPlan.md','source.py','replica.py','test_source.py','test_replica.py','audit.py')
METHOD=('Plan.md','Exchange.md')

def b(obj):
    return (json.dumps(obj,sort_keys=True,indent=2,allow_nan=False,ensure_ascii=True,default=str)+'\n').encode('ascii')

def save(name,raw,allow):
    p=HERE/name
    require(p.resolve()==p and p.parent==HERE,'Target')
    if allow and not p.exists():
        with p.open('xb') as f:f.write(raw)
    require(p.read_bytes()==raw,'Unexpected content '+name)
    return digest(raw)

def seal_info():
    files={name:digest((HERE/name).read_bytes()) for name in SEAL}
    plan={name:digest((HERE.parent/name).read_bytes())for name in METHOD}
    tests=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(mod) for mod in [test_source,test_replica])
    results=unittest.TextTestRunner(stream=sys.stderr,verbosity=1).run(tests)
    require(results.wasSuccessful() and not results.skipped and results.testsRun==18,'Synthetic checks')
    return dict(inputs=files,method=plan,tests=results.testsRun,synthetic_paths=len(CASES),expected_stamp=ARCHIVE)

def seal():
    info=seal_info()
    name='Seal.json'
    require(not (HERE/name).exists(),'Already pinned')
    info['frozen']=datetime.datetime.now(datetime.timezone.utc).isoformat()
    print('independent seal',save(name,b(info),True))

def checkpin(pin):
    blob=(HERE/'Seal.json').read_bytes()
    require(digest(blob)==pin,'Wrong seal')
    ref=json.loads(blob)
    info=seal_info()
    info['frozen']=ref['frozen']
    require(b(info)==blob,'Changed review inputs')

def score(equity,pin,mode):
    require(mode in {'save','repeat'} and re.fullmatch('[a-f0-9]{64}',equity),'Release')
    checkpin(pin)
    tape=Tape(*load(equity))
    manifest=dict(seal=pin,equity=equity,crypto=ARCHIVE,results={},errors=[],cases=0,months=0,orders=0)
    monthio,orderio=io.StringIO(),io.StringIO()
    mw=csv.DictWriter(monthio,MONTH,lineterminator='\n')
    ow=csv.DictWriter(orderio,ORDER,lineterminator='\n')
    mw.writeheader()
    ow.writeheader()
    for case in CASES:
        acct=Book(case)
        if not acct.run(tape):
            manifest['errors'].append(acct.fail)
        mw.writerows(acct.months)
        ow.writerows(acct.orders)
        manifest['cases']+=1
        manifest['months']+=len(acct.months)
        manifest['orders']+=len(acct.orders)
    for name,io_ in [('Months.csv',monthio),('Orders.csv',orderio)]:
        manifest['results'][name]=save(name,io_.getvalue().encode('ascii'),mode=='save')
    pin2=save('Receipt.json',b(manifest),mode=='save')
    print('independent receipt',pin2,'cases',manifest['cases'],'months',manifest['months'],'orders',manifest['orders'],'unresolved',len(manifest['errors']))

if __name__=='__main__':
    require(sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12),'Python 3.12 -B -I -S')
    cmd,*args=sys.argv[1:]
    if cmd=='seal' and not args: seal()
    elif cmd=='verify' and len(args)==1:checkpin(*args)
    elif cmd=='release' and len(args)==3:score(*args)
    else:raise ValueError('Unknown command')
