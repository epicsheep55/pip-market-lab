"""Use 'seal' first. Scoring requires both calculation seals and operator release."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from inputs import HERE,sha,read,archive,check,OLD,LAB
from model import all_cases,M_HEADER,O_HEADER,P_HEADER
import csv,io,json,datetime,unittest
from test_model import Cases
FILES=['Plan.md','Exchange.md','inputs.py','model.py','study.py','test_model.py']
RECORD=HERE/'Lead.json'
ALLOWED='09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58'
def encode(obj):return (json.dumps(obj,sort_keys=True,ensure_ascii=True,indent=2)+'\n').encode()
def stable(path,raw):
    check(path.resolve()==path and path.parent==HERE,'destination')
    if not path.exists():
        with path.open('xb')as f:f.write(raw)
    check(read(path)==raw,'changed '+path.name)
    return sha(raw)
def pins():
    return {f:sha(read(HERE/f))for f in FILES}
def tests():
    s=io.StringIO()
    result=unittest.TextTestRunner(stream=s).run(unittest.defaultTestLoader.loadTestsFromTestCase(Cases))
    check(result.wasSuccessful(),s.getvalue())
    return result.testsRun
def seal():
    n=tests()
    values=dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),files=pins(),crypto=OLD,equity=ALLOWED,tests=n)
    check(not RECORD.exists(),'already sealed')
    print('lead',stable(RECORD,encode(values)),n)
def run(primary_pin,other_path,other_pin):
    check(Path(other_path).name==other_path,'path')
    other=HERE/'independent'/other_path
    p=json.loads(read(RECORD,primary_pin))
    check(p['files']==pins()and p['tests']==tests()and p['equity']==ALLOWED and p['crypto']==OLD,'frozen code')
    read(other,other_pin)
    seq,audit=archive(ALLOWED)
    out={}
    for f,head in [('Months.csv',M_HEADER),('Orders.csv',O_HEADER),('Position.csv',P_HEADER)]:
        out[f]=s=io.StringIO()
        csv.writer(s,lineterminator='\n').writerow(head)
    total=counts=events=0
    for r in all_cases(seq):
        total+=1
        counts+=len(r.months)
        events+=len(r.orders)
        for f,vals in [('Months.csv',r.months),('Orders.csv',r.orders),('Position.csv',r.positions)]:
            csv.writer(out[f],lineterminator='\n').writerows(vals)
    check(total==252 and counts==28*(78+48+30+72),'coverage')
    check(pins()==p['files'],'code changed')
    read(RECORD,primary_pin);read(other,other_pin)
    files={name:stable(HERE/name,s.getvalue().encode('ascii'))for name,s in out.items()}
    rec=dict(lead=primary_pin,independent=other_path,independent_hash=other_pin,source=audit,files=files,
              scenarios=total,months=counts,events=events)
    print('score',stable(HERE/'Score.json',encode(rec)),total,counts,events)
if __name__=='__main__':
    check(sys.version_info[:2]==(3,12)and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode and __debug__,'isolated 3.12')
    if sys.argv[1:]==['seal']:seal()
    elif len(sys.argv)==5 and sys.argv[1]=='score':run(*sys.argv[2:])
    else:raise SystemExit('seal or score PRIMARY_DIGEST SECONDARY_SEAL_NAME SECONDARY_DIGEST')
