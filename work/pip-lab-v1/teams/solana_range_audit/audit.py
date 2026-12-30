"""PIP-96 independent sealed reproduction. No source runs before explicit release."""
import gzip,hashlib,io,json,re,sys,time,runpy
from pathlib import Path
from types import SimpleNamespace
HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
LEAD=HERE.parent/'solana_range'
DOCS={'Plan.md':'f7ce0bea8876524a8f55f7a048ec6287b06144103b1143bbcbc694e0ccb0d5bc',
      'Schema.md':'b0939e8eb76b5abc9f1aa44141020ce7b0071de45e1614534e90b4f6afc06431'}
SCRIPTS='bars.py replay.py match.py audit.py test_bars.py test_replay.py test_match.py Protocol.md'.split()
def local(name):
    return SimpleNamespace(**runpy.run_path(str(HERE/(name+'.py'))))
r=local('replay')
matcher=local('match')
need=r.b.need
def packet(x):
    return (json.dumps(x,allow_nan=False,sort_keys=True,separators=(',',':'))+'\n').encode('ascii')
def sha(x):
    return hashlib.sha256(x).hexdigest()
def digest(f):
    need(f==f.resolve()and f.is_file(),'expected ordinary file')
    with f.open('rb')as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def checkfile(path,pin):
    need(type(pin)is str and re.fullmatch('[a-f0-9]{64}',pin) and digest(path)==pin,'input hash mismatch')
def save(name,value):
    path=HERE/name
    need(path.resolve()==path and path.parent==HERE)
    data=packet(value)
    if not path.exists():
        with path.open('xb')as f:f.write(data)
    checkfile(path,sha(data))
    return sha(data)
def spec():
    for name,pin in DOCS.items():checkfile(LEAD/name,pin)
    return dict(contract=DOCS,files={x:digest(HERE/x)for x in SCRIPTS})
def lock():
    need(not (HERE/'Seal.json').exists(),'method already frozen')
    design=spec()
    tests={k:local(k).exercise()for k in ('test_bars','test_replay','test_match')}
    need(design==spec(),'method changed during test')
    pin=save('Seal.json',dict(design=design,synthetic=tests,at=int(time.time())))
    print('seal',pin,tests)
def guard(pin):
    f=HERE/'Seal.json'
    checkfile(f,pin)
    need(json.loads(f.read_bytes())['design']==spec(),'method mismatch')

def mini(record):
    brief={k:v for k,v in record.items()if k!='trades'}
    brief['trade_digest']=sha(packet(record['trades']))
    brief['contributors']=r.contribution(record)
    return brief
def compute(grids,dest):
    events=r.tape(grids)
    summary=dict(accounts={},passives={},calendar={s:g.status() for s,g in grids.items()},signals={})
    for w,(start,end)in r.WINDOWS.items():
        i,j=((t-r.b.START)//r.HOUR for t in (start,end))
        summary['signals'][w]=r.frequencies(events,i,j)
    with gzip.GzipFile(fileobj=dest,filename='',mode='wb',compresslevel=6,mtime=0)as stream:
        for section,key,account in r.cases(grids,events):
            need(key not in summary[section])
            summary[section][key]=mini(account)
            stream.write(packet([section,key,account]))
    need(len(summary['accounts'])==96 and len(summary['passives'])==36,'scenario count')
    summary['checks']=r.checks(summary)
    return summary
def compare(grids,summary,text):
    signals=r.tape(grids)
    def path(section,key):
        pieces=key.split('/')
        window,case=pieces[:2]
        rule,roster=pieces[2:]if section=='accounts'else('passive',pieces[2])
        i,j=((t-r.b.START)//r.HOUR for t in r.WINDOWS[window])
        trip=r.simulate(grids,signals,i,j,case,rule,roster)
        need(packet(mini(trip))==packet(summary[section][key]),'independent replay changed')
        return trip
    need(r.checks(summary)==summary['checks'])
    return matcher.match(text,summary,path)
def data(pin):
    file=LAB/'solana_history'/'three.csv'
    checkfile(file,pin)
    with file.open('rb')as stream:grids,_=r.b.ingest(stream,r.HOUR,pin=pin)
    return grids,file
def score(seal,source):
    guard(seal)
    grids,filename=data(source)
    led=HERE/'Ledger.jsonl.gz'
    need(not led.exists() and led.resolve()==led,'archive already exists')
    with led.open('xb')as dest:report=compute(grids,dest)
    report.update(method=seal,source=source,ledger=digest(led))
    guard(seal)
    checkfile(filename,source)
    print('summary',save('Summary.json',report),'ledger',report['ledger'])
    print('criteria',report['checks'])
def verify(seal,source,own,theirs):
    guard(seal)
    f=HERE/'Summary.json'
    g=LEAD/'Results.json'
    checkfile(f,own)
    checkfile(g,theirs)
    summary=json.loads(f.read_bytes())
    need(summary['method']==seal and summary['source']==source)
    checkfile(HERE/'Ledger.jsonl.gz',summary['ledger'])
    grids,filename=data(source)
    with g.open('rt',encoding='utf-8')as stream:counts=compare(grids,summary,stream)
    guard(seal)
    for path,pin in ((f,own),(g,theirs),(filename,source),(HERE/'Ledger.jsonl.gz',summary['ledger'])):checkfile(path,pin)
    result=dict(method=seal,source=source,independent=own,lead=theirs,verified=counts)
    print('matched',save('Match.json',result),counts)
if __name__=='__main__':
    need(sys.version_info[:2]==(3,12)and __debug__ and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode)
    args=sys.argv[1:]
    if args==['seal']:lock()
    elif len(args)==3 and args[0]=='score':score(*args[1:])
    elif len(args)==5 and args[0]=='match':verify(*args[1:])
    else:raise ValueError('expected seal, score or match with approved digests')
