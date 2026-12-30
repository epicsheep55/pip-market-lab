"""Validate precommitted inputs and regenerate the sizing examples offline."""
import hashlib,json,datetime,sys
from amounts import *
sys.path.insert(0,str(ROOT.parent/'holding'))
import produce
import wire
PLAN='62df45bc831301b345de7f8fc7d5391eed88d472208875ad25c18f1d211c37b9'
HOLD='d882f5a548e785c26db5da20a0292ee4e73ceb049beac2b708ca0a149eff7099'

def verify():
    check=produce.doc(ROOT/'Protocol.json')
    require(produce.sha(ROOT/'Protocol.json')==PLAN,'size protocol')
    require(check['range']==[2,9],'plan range')
    files=[ROOT/'Test.md',ROOT.parent/'holding'/'code.json']+[D/k for k in (
        'Depth.md','interior.py','capture-lock.json','formula-lock.json','wire.py','reconcile.py')]
    require({x.name:produce.sha(x)for x in files}==check['pins'],'study files')
    due=produce.verify_protocol(HOLD)
    when=datetime.datetime.fromisoformat(check['when'])
    require(when.tzinfo and when.timestamp()<due['2a'],'plan timing')
    require(tuple(TOKENS)==tuple(interior.WATCH) and ORIGINAL==interior.PRINCIPAL,'depth parameters')
    return due

def safe(value):
    if isinstance(value,F):return str(value)
    raise ValueError('unsupported object')
def compact(obj):
    return (json.dumps(obj,sort_keys=True,separators=(',',':'),default=safe,allow_nan=False)+'\n').encode()
def evaluate(n):
    require(type(n)is int and 2<=n<=9,'last closed pair')
    due=verify()
    evidence=produce.data(n,HOLD)
    coverage=evidence['identities']
    rows=[];openings=[]
    for index in range(2,n+1):
        a,b=[D/'normalized'/(str(index)+j+'.json')for j in 'ab']
        proof=D/'scores'/(str(index)+'.json')
        for f in (a,b,proof):
            require(produce.sha(f)==coverage[f.name],'changed observation')
        stamp,group=pair(produce.doc(a),produce.doc(b),produce.doc(proof))
        openings.append(stamp)
        rows.extend(group)
    require(len(rows)==18*(n-1),'number of states')
    require(len({(r['index'],r['asset'],r['style'],r['case'])for r in rows})==len(rows),'duplicate row')
    return dict(through=n,sha=PLAN,period=due['2a'],end=due[str(n)+'b'],files=coverage,
        original=ORIGINAL,limit=CEILING,minimum=MINIMUM,fee=ONE_SIDE,case=SETUPS,
        fixed={k:terms(ANCHOR,x) for k,x in SETUPS.items()},openings=openings,rows=rows)
