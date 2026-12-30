"""Offline PIP-222 reviewer. Excludes lead implementation and outcomes."""
import sys,json,datetime,unittest,io,contextlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import check,raw,sha,HERE
from archive import report,load,encode,SOURCE_PIN
from replay import run_all,FrozenExit
from proof import bounds
from economy import analyze
import synthetic
PROTOCOL='999dfb6aefd53f7cceb8f2723485ba0ac5b7260df9cae2f994135af7afbcb2c1'
FILES=('Challenge.md','archive.py','replay.py','rank.py','synthetic.py','perform.py','economy.py','proof.py')
def stamp():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()
def pins():
    protocol=raw(HERE.parent/'Protocol.json')
    check(sha(protocol)==PROTOCOL,'method changed')
    for name,h in json.loads(protocol)['pins'].items():
        check(sha(raw(HERE.parent/name))==h,'plan drift')
    return {'study':PROTOCOL,'source':SOURCE_PIN,'files':{n:sha(raw(HERE/n)) for n in FILES}}
def trials():
    tests=unittest.defaultTestLoader.loadTestsFromModule(synthetic)
    result=unittest.TestResult()
    tests.run(result)
    check(result.wasSuccessful() and result.testsRun==20,'synthetic check')
    return result.testsRun
def freeze():
    spec=pins()
    spec['tests']=trials()
    spec['time']=stamp()
    print('sealed',report('Seal.json',encode(spec)),spec['time'])
def run(seal,lead):
    ps=pins()
    b=raw(HERE/'Seal.json')
    check(sha(b)==seal,'local receipt')
    j=json.loads(b)
    check(all(v==j[k] for k,v in ps.items()),'local change')
    check(len(lead)==64 and all(c in '0123456789abcdef' for c in lead),'missing operator seal')
    check(trials()==j['tests'],'new synthetic result')
    t=stamp()
    panel=load()
    try:
        paths,files=run_all(panel)
    except FrozenExit as e:
        report('Blocked.json',encode(dict(since=t,trigger=e.args)))
        raise
    overview,trace=bounds(panel)
    economics,by_month,attr=analyze(paths)
    files.update({'Ranking.json':encode(overview),'Ambiguity.csv':trace,
        'Economy.json':encode(economics),'Monthly.csv':by_month,'Attribution.csv':attr})
    check(pins()==ps,'study changed')
    out={n:report(n,data) for n,data in files.items()}
    dest=HERE/'Run.json'
    if dest.exists():
        prev=json.loads(raw(dest))
        check(prev['outputs']==out and prev['review']==seal and prev['lead']==lead,'different replay')
        print('identical',sha(raw(dest)))
    else:
        record=dict(since=t,until=stamp(),review=seal,lead=lead,outputs=out)
        print('recorded',report('Run.json',encode(record)))
    print(overview)
if __name__=='__main__':
    check(sys.flags.no_site and sys.flags.dont_write_bytecode and sys.flags.isolated and sys.version_info[:2]==(3,12),'Python 3.12 -B -I -S')
    if sys.argv[1:]==['seal']:freeze()
    elif len(sys.argv)==4 and sys.argv[1]=='score':run(*sys.argv[2:])
    else:raise ValueError('seal | score review-hash lead-hash')
