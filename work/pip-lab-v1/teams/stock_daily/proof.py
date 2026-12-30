"""Freeze a daily scanner experiment, score only pinned evidence, and reproduce."""
from datetime import datetime, timezone
import hashlib,json,re,sys,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from source import check, load
from scanner import scan
from replay import score
from daily_risk import report

PRIMARY=HERE/'primary'
SEAL=HERE/'Seal.json'
FILES=(
    'source.py','scanner.py','replay.py','daily_risk.py','daily.py','test_daily.py','test_risk.py','proof.py',
    'Plan.md','Followup.md','fixtures/preview.csv',
    'calendar_check/sessions.py','calendar_check/Calendar.json','calendar_check/verify.py',
    'independent/Before.json','independent/CalendarProof.json','independent/DrawdownSeal.json',
    'preflightA/replay.py','preflightA/test_daily.py','preflightA/Preflight.log'
)
def digest(b):
    return hashlib.sha256(b).hexdigest()

def enc(x):
    return (json.dumps(x,sort_keys=True,indent=2,allow_nan=False,ensure_ascii=True)+'\n').encode('ascii')

def read(path):
    check(path.is_file() and path.is_relative_to(HERE) and path==path.resolve(),'Unexpected file')
    return path.read_bytes()

def save(path,b,create):
    check(path.is_relative_to(HERE) and path.resolve()==path,'Bad target')
    if create:
        with path.open('xb') as f:
            f.write(b)
    check(read(path)==b,'Result changed')
    return digest(b)

def preflight():
    import test_daily,test_risk
    suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(m) for m in (test_daily,test_risk))
    out=unittest.TestResult()
    suite.run(out)
    check(out.wasSuccessful() and out.testsRun==26 and not out.skipped,'Synthetic tests failed')
    records={name:digest(read(HERE/name)) for name in FILES}
    check(records['calendar_check/Calendar.json']=='e9b7af565941235208b74f0ab1c2ce66e36c6f4ea493a4bcfabaffdede212dd6','Calendar revision')
    check(records['independent/Before.json']=='ca51d86052cc007422c0522c41eedbc28099a9c160c9618843a22d9fcb8c9457','Independent revision')
    check(records['independent/DrawdownSeal.json']=='f1fdb7160c7bc00279fbe31e329e6065a8a46620be78158cc24937b7dcdcb4ed','Daily revision')
    return {'files':records,'task':'PIP-233','synthetic_tests':out.testsRun,'network_requests':0}

def frozen(pin):
    b=read(SEAL)
    check(digest(b)==pin,'Freeze digest')
    doc=json.loads(b)
    check(enc(doc)==b and doc['preflight']==preflight(),'Changed source')
    return doc

def run(cmd,pin,file,ref,as_of):
    frozen(pin)
    a=load(file,ref,as_of)
    snap=scan(a)
    history=score(a)
    risk=report(a,history)
    create=cmd=='score'
    if create:
        PRIMARY.mkdir()
    docs={'Scan.json':snap,'Study.json':history,'DailyRisk.json':risk}
    ids={k:save(PRIMARY/k,enc(v),create) for k,v in docs.items()}
    receipt={'task':'PIP-233','seal':pin,'source_sha256':a.digest,
             'through_as_of_lf_sha256':a.prefix_digest,'as_of':a.as_of,
             'first_session':a.dates[0].isoformat(),'sessions':len(a.dates),
             'instruments':len(a.prices),'digests':ids}
    check(load(file,ref,as_of)==a,'Price file drift')
    check(frozen(pin)['preflight']['synthetic_tests']==26,'Test drift')
    root=save(PRIMARY/'Results.json',enc(receipt),create)
    print(cmd,root)
    for k,v in ids.items():print(k,v)

if __name__=='__main__':
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__,
          'Python 3.12 -B -I -S required')
    cmd,*args=sys.argv[1:]
    if cmd=='freeze' and not args:
        check(not PRIMARY.exists(),'Existing results')
        doc={'preflight':preflight(),'time_utc':datetime.now(timezone.utc).isoformat(timespec='seconds')}
        print('seal',save(SEAL,enc(doc),True))
    elif cmd in ('score','check') and len(args)==4:
        run(cmd,*args)
    elif cmd=='preflight' and len(args)==1:
        print('offline checks',frozen(args[0])['preflight']['synthetic_tests'])
    else:
        raise SystemExit('freeze | preflight SEAL | score/check SEAL FILE FILE_SHA256 AS_OF')
