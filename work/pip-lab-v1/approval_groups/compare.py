"""Aggregate repeated public approvals. No operational code or account inputs."""
import sys,time,json,hashlib,math,itertools,random
from fractions import Fraction
from pathlib import Path
from importlib.util import spec_from_file_location,module_from_spec
HERE=Path(__file__).resolve().parent
LAB=HERE.parent
PLAN='8f220451ecd94da56b4fe1d476f308c03b0909459bf0be0c28f5295a97447477'
CHECK='1de8b2f1507f66e1e7e6903d70568873892e370f28feefa8f4528cde081c51ed'
FIRST=1798461000
NAMES=('old','sol','unresolved','ambiguous','absent')
def require(cond):
    if not cond:raise ValueError('invalid input')
def sha(b):return hashlib.sha256(b).hexdigest()
def raw(p):
    require(p.resolve()==p and p.is_relative_to(LAB) and p.stat().st_size<3000000)
    return p.read_bytes()
def read(p,h):
    b=raw(p);require(sha(b)==h);return json.loads(b)
def enc(v):return (json.dumps(v,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
def write(name,v):
    p=HERE/name
    require(p.parent==HERE and p.resolve()==p)
    b=enc(v)
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    require(raw(p)==b)
    return sha(b)
def mod(key,p):
    sp=spec_from_file_location(key,p)
    x=module_from_spec(sp);sp.loader.exec_module(x);return x
scope=read(HERE/'Design.json',PLAN)
require(scope['at']<FIRST)
for f,h in scope['inputs'].items():require(sha(raw(LAB/f))==h)
ip=LAB/'teams/repeat_critique/verify.py'
require(sha(raw(ip))==CHECK)
compare=mod('contrast119',ip)
source=mod('source107',LAB/'notice/check.py')
require(source.parent.WINDOWS[4][0]==FIRST)
NP=scope['inputs']['notice/Design.json']
require(source.method()==read(LAB/'notice/Design.json',NP)['inputs'])
def count(pools):
    out=dict.fromkeys(['approvals','pools','groups','multi','max_group','additional','same','changed','unknown'],0)
    out['matrix']={k:dict.fromkeys(NAMES,0)for k in NAMES}
    for pool in pools:
        require(pool)
        out['pools']+=1
        for a,c,label in pool:
            require(type(a) in (float,int)and a>0 and math.isfinite(a)and type(c)is int and c>0 and label in NAMES)
        previous=None
        for a,c,label in sorted(pool):
            sec=Fraction(str(a))
            out['approvals']+=1
            if previous is not None: require(previous[0]<sec and previous[1]<c)
            if previous is None or sec-start>120:
                length=1
                start=sec
                first=label
                out['groups']+=1
            else:
                length+=1
                out['additional']+=1
                if length==2:out['multi']+=1
                out['matrix'][first][label]+=1
                k='unknown'
                if first in NAMES[:2] and label in NAMES[:2]:
                    k='same' if first==label else 'changed'
                out[k]+=1
            previous=sec,c
            out['max_group']=max(length,out['max_group'])
    check(out)
    require(out==compare.count(pools))
    return out
def check(x):
    require(x['approvals']==x['groups']+x['additional'] and x['pools']<=x['groups'])
    require(x['additional']==x['same']+x['changed']+x['unknown']==sum(sum(row.values())for row in x['matrix'].values()))
    require(0<=x['multi']<=min(x['groups'],x['additional']))
    require(x['same']==sum(x['matrix'][r][r]for r in NAMES[:2]))
    require(x['changed']==x['matrix']['sol']['old']+x['matrix']['old']['sol'])
    require((x['max_group']==0)==(x['approvals']==0))
def observe(i,block,notice):
    a,b=source.parent.WINDOWS[i]
    require(time.time()>=b+3630)
    v=read(LAB/'notice'/('Period-%d.json'%i),notice)
    require(v==dict(i=i,from_utc=a,until_utc=b,method=NP,public=block,counts=v['counts']))
    require(source.reviews(i,block)==v['counts'])
    # Use only the same in-memory ordering as the validated parent grouping.
    collected=[]
    orig=source.classify_all
    def combined(items,records):
        actual=orig(items,records)
        require(actual==v['counts'])
        by=source.index(records)
        pools=[]
        for g,proof in items:
            if g=='first':pools.append([])
            require(g in ('first','repeat') and pools)
            cat=source.classify(proof,by)
            require(cat==source.other.classify(proof,records))
            pools[-1].append((proof['at'],proof['cycle'],cat))
        item=count(pools)
        require(item['pools']==sum(actual['first'].values()) and item['approvals']==sum(actual['all'].values()))
        collected.append(item)
        return actual
    source.classify_all=combined
    try:require(source.reviews(i,block)==v['counts'])
    finally:source.classify_all=orig
    require(len(collected)==1)
    return collected[0]
def synthetic():
    require(count([])['approvals']==0)
    case=[[(100,1,'old'),(220,2,'sol'),(221,3,'sol'),(330,4,'sol'),(350,5,'absent')],[(100,1,'absent'),(103,2,'absent')]]
    x=count(case)
    require([x[k]for k in ('pools','groups','multi','additional','same','changed','unknown','max_group')]==[2,4,3,3,1,1,1,2])
    n=0
    for t in [119.999999,120,120.000001]:
        for p,q in itertools.product(NAMES,repeat=2):
            z=count([[(1000+t,2,q),(1000,1,p)]])
            require(z['groups']==1+int(t>120));n+=1
    for L in [[(100,2,'old'),(100,3,'sol')],[(100,2,'old'),(101,2,'old')],[(100,3,'old'),(101,1,'old')]]:
        for f in (compare.count,count):
            try:f([L])
            except ValueError:n+=1
            else:require(False)
    rng=random.Random(119)
    for j in range(600):
        pools=[]
        for k in range(rng.randrange(8)):
            t=1000;arr=[]
            for m in range(rng.randrange(1,17)):
                t+=rng.choice([1,20,60,119,120,121,180])
                arr.append((t,m+1,rng.choice(NAMES)))
            rng.shuffle(arr);pools.append(arr)
        count(pools);n+=1
    return n+2
def add(rows):
    result=count([])
    for row in rows:
        check(row)
        for k in result:
            if k=='matrix':
                for a,b in itertools.product(NAMES,repeat=2):result[k][a][b]+=row[k][a][b]
            elif k=='max_group':result[k]=max(result[k],row[k])
            else:result[k]+=row[k]
    check(result);return result
def main(argv):
    require(sys.version_info[:2]==(3,12)and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode)
    spec=dict(plan=PLAN,code=sha(raw(Path(__file__).resolve())),independent=CHECK)
    if argv==['test']:
        print('tests',synthetic());return
    if argv==['freeze']:
        require(not (HERE/'Code.json').exists())
        print('frozen',write('Code.json',dict(spec=spec,tests=synthetic(),at=int(time.time()))));return
    task,pin,*args=argv
    data=read(HERE/'Code.json',pin);require(data['spec']==spec and data['at']<FIRST)
    if task=='take':
        j,h,n=args;i=int(j);require(0<=i<7)
        val=observe(i,h,n)
        proof=write('Groups-%d.json'%i,dict(i=i,pin=pin,block=h,notice=n,values=val))
        print('groups',i,proof,{k:v for k,v in val.items() if k!='matrix'})
    elif task=='total':
        require(len(args)in(4,7))
        items=[]
        for i,each in enumerate(args):
            if each=='missing':continue
            g,h,n=each.split('/')
            obj=read(HERE/('Groups-%d.json'%i),g)
            require(obj==dict(i=i,pin=pin,block=h,notice=n,values=obj['values']))
            v=read(LAB/'notice'/('Period-%d.json'%i),n)
            require(v['i']==i and v['public']==h and v['method']==NP)
            require(sum(v['counts']['all'].values())==obj['values']['approvals'])
            items.append((i,obj['values']))
        result=dict(parts=args,missing=[i for i,x in enumerate(args)if x=='missing'],pin=pin,earlier=add([v for i,v in items if i<4]))
        if len(args)==7:result['new']=add([v for i,v in items if i>=4])
        print('sum',len(args),write('Sum-%d.json'%len(args),result))
        for cat in ('earlier','new'):
            if cat in result:print(cat,{k:v for k,v in result[cat].items()if k!='matrix'})
    else:require(False)
if __name__=='__main__':
    try:main(sys.argv[1:])
    except Exception as ex:raise SystemExit('No groups released. Input check failed. '+type(ex).__name__)
