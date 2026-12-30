"""Hash original sources and refuse all changes on replay."""
import datetime as dt
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parents[1]
OLD = ROOT.parent / 'bill_buffer'
STEP = LAB / 'cash_step'
assert __debug__ and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def js(o):
    return (json.dumps(o,indent=2)+'\n').encode()

def fixed(name,data):
    p = ROOT/name
    if p.exists():
        assert p.read_bytes()==data, 'changed output '+name
    else:
        with p.open('xb') as f:
            f.write(data)

def check(files,root):
    for file,h in files.items():
        assert sha(root/file)==h, 'changed source '+file

def upstream():
    anchors = {'../bill_buffer/Receipt.json':'ae64e66ffb82a5bfba78207a9cbb8965b1cc400a2ec5062593b2999fc3084e09',
               '../../cash_step/Receipt.json':'f3dc495fa612f6e62da0a2ab93fdef10495262e4823d6bafcfdd0419dc4faaec'}
    check(anchors,ROOT)
    for name in ['Receipt.json','Code.json','Inputs.json']:
        check(json.loads((OLD/name).read_bytes())['files'], OLD)
    check(json.loads((STEP/'Receipt.json').read_bytes()),STEP)
    check(json.loads((STEP/'Freeze.json').read_bytes()),LAB)
    return anchors

def lock(name,paths):
    assert not (ROOT/name).exists(), 'already sealed'
    fixed(name,js({'UTC':dt.datetime.now(dt.UTC).isoformat(),'files':{x:sha(ROOT/x) for x in paths}}))
    print(name,sha(ROOT/name))

def check_local(name):
    check(json.loads((ROOT/name).read_bytes())['files'],ROOT)

def verify():
    upstream()
    check_local('Inputs.json')
    check_local('Code.json')
    if (ROOT/'Receipt.json').exists():
        check_local('Receipt.json')

if __name__=='__main__':
    if sys.argv[1:]==['plan']:
        lock('Inputs.json',['locks.py','Plan.md',*upstream(),
              '../bill_buffer/Plan.md','../bill_buffer/replay.py','../bill_buffer/Months.csv',
              '../bill_buffer/Cases.csv','../../cash_step/Plan.md','../../cash_step/Months.csv',
              '../monthly_test/Settlement.csv','../monthly_test/Factors.csv','../monthly_test/Yields.csv',
              '../monthly_test/cash_dates/Action.csv','../december_three/Register.csv','../../multi_asset/Adjusted.csv'])
    elif sys.argv[1:]==['code']:
        upstream()
        check_local('Inputs.json')
        lock('Code.json',['Inputs.json','study_calendar.py'])
    elif sys.argv[1:]==['results']:
        verify()
        lock('Receipt.json',['Code.json','Results.json','Cases.csv','Months.csv','Allocations.csv','Reductions.csv'])
    else:
        verify()
        check_local('Receipt.json')
        print('All receipts verified')
