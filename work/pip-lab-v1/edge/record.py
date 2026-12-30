"""Use a closed public period only. No service or authorization required."""
import collections,hashlib,json,sys,time
from pathlib import Path
from counts import analyse,half,hurdle
HERE=Path(__file__).resolve().parent
V=HERE.parent/'visits'
SOURCE='537036f5ae567d443d16b5be98d037c5eeacdf67d9f7cfe86ab04aa96de4557d'
BASE=1798416000
SECONDS=7200
STARTS=[BASE+SECONDS*i for i in range(10)]
LOCK=HERE/'Design.json'
def require(ok,reason='bad input'):
    if not ok:raise ValueError(reason)
def raw(p):
    require(p.resolve()==p and p.parent in (HERE,V)and p.is_file()and 0<p.stat().st_size<1_000_000)
    return p.read_bytes()
def sha(x):return hashlib.sha256(x).hexdigest()
require(sha(raw(V/'review.py'))==SOURCE)
sys.path.insert(0,str(V))
import review
sys.path.pop(0)
require(Path(review.__file__).resolve()==V/'review.py')
def place(filename,data):
    p=HERE/filename
    require(p.resolve()==p and p.parent==HERE)
    payload=review.enc(data)+b'\n'
    if not p.exists():
        with p.open('xb')as f:f.write(payload)
    require(raw(p)==payload,'write conflict')
    return sha(payload)
def spec():
    return dict(reader=SOURCE,starts=STARTS,duration=SECONDS,files={n:sha(raw(HERE/n))for n in ('Plan.md','counts.py','record.py','test_counts.py')},
        hurdles={k:str(hurdle(k))for k in ('standard','stress')})
def convert(rows,errors,a,b):
    memo=collections.defaultdict(list)
    count=collections.Counter((v['cycle'],v['pool'][0])for v in rows)
    items=[]
    for v in sorted(rows,key=lambda x:(x['at'],x['cycle'])):
        if count[v['cycle'],v['pool'][0]]>1:
            errors['duplicate']+=1
            continue
        if a<=v['at']<b:
            if v['market']:
                f=review.observe(v,memo[v['pool']])
                q=v['cur']
                items.append(dict(at=v['at'],pool=v['pool'],cycle=v['cycle'],yes=v['yes'],history=f['history_consistent'],
                     approved=v['approved'],time=q['observed_at'],price=q['price']))
            else:errors['other_roster']+=1
        memo[v['pool']].append(v['observed'])
    x=analyse(items,a,b)
    x['excluded']=dict(errors)
    x['integrity']=not x['history_missing']and all(t in ('reference_or_other','other_roster')for t in errors)
    return x
def validate(pin):
    blob=raw(LOCK)
    require(sha(blob)==pin,'seal')
    content=review.decode(blob)
    require(review.enc(content['design'])==review.enc(spec()) and content['at']<BASE,'frozen inputs')
def take(k,pin):
    validate(pin)
    require(0<=k<10)
    a=STARTS[k];b=a+SECONDS
    require(time.time()>=b+30,'unfinished')
    name=f'block-{k}.json'
    require(not(HERE/name).exists(),'already received')
    rows,errors=review.source(a,b)
    result=convert(rows,errors,a,b)
    validate(pin)
    print(k,place(name,dict(pin=pin,block=k,summary=result)))
    print('eligible',result['eligible'],'history missing',result['history_missing'],'gap',result['max_gap_seconds'],'integrity',result['integrity'])
    for label in ('strong','other','paired'):
        y=result[label]
        print(label,y['starts'],y['primary']['priced'],y['primary'].get('stress',{}).get('cleared',y['primary'].get('wins')))
def report(pin,ary):
    validate(pin)
    require(len(ary)in (5,10))
    blocks=[]
    for k,h in enumerate(ary):
        blob=raw(HERE/f'block-{k}.json')
        require(sha(blob)==h)
        v=review.decode(blob)
        q=v['summary']
        require(v['block']==k and v['pin']==pin and q['start']==STARTS[k]and q['end']==STARTS[k]+SECONDS)
        blocks.append(q)
    totals=[half(blocks[i:i+5])for i in range(0,len(blocks),5)]
    print('cumulative',len(ary),place(f'Summary-{len(ary)}.json',dict(pin=pin,inputs=ary,halves=totals,complete=len(ary)==10)))
    for q in totals:print(q)
def main(args):
    require(sys.version_info[:2]==(3,12) and __debug__)
    if args==['freeze']:
        require(time.time()<BASE and not LOCK.exists())
        print(place(LOCK,dict(at=time.time(),design=spec())))
    elif len(args)==3 and args[0]=='take':take(int(args[1]),args[2])
    elif args[0]=='report':report(args[1],args[2:])
    else:raise ValueError()
if __name__=='__main__':main(sys.argv[1:])
