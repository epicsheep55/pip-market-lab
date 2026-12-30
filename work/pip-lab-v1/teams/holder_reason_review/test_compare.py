"""Independent synthetic cases. No public records, no reads outside the review directory."""
from pathlib import Path
from hashlib import sha256
from collections import Counter
from decimal import Decimal, localcontext
from itertools import product
from math import nextafter, inf, nan
import json, runpy, sys

HERE = Path(__file__).resolve().parent
PIN = 'a142970588fd2f763d1a13c49cc3b822bd058b037a46383275e28f45bfe97a7c'


def require(x):
    if not x:
        raise AssertionError('synthetic check failed')


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def point(t, lag=0, top=20, largest=4, **opts):
    row = dict(at=t+lag, audit_at=t, top=top, largest=largest,
               safe=True, freeze_disabled=True, mint_disabled=True)
    row.update(opts)
    return row


def test():
    code = HERE/'compare.py'
    require(digest(code)==PIN)
    classify=runpy.run_path(str(code))['category']
    checks, expected=Counter(), Counter()
    def case(group, want, points):
        before=repr(points)
        got=classify(points)
        if type(got) is not str or got!=want or before!=repr(points):
            raise AssertionError((group, want, got, checks[group]))
        checks[group]+=1
        expected[want]+=1
    a,b,c=point(5000),point(5300),point(5600)
    case('age','wait',[])
    case('age','wait',[a,c])
    case('age','wait',[a,b,point(5599.999)])
    case('age','stable',[a,b,c])
    case('age','stable',[point(5000,120),b,point(5600,120)])
    case('age','wait',[point(5000,120.001),b,c])
    case('age','wait',[a,point(5300,-1),c])
    case('age','stable',[point(2000),b,c])
    case('age','wait',[point(1999.5,1),b,c])
    case('age','stable',[a,b,point(5500),point(5600)])
    case('age','wait',[a,b,point(5500),point(5600,121)])
    case('age','stable',[a,b,c,point(5600,121)])  # duplicate stamp already retained
    case('age','wait',[a,point(5601),point(5600,3)])
    case('age','stable',[a,b,point(5601,safe=False),point(5600,3)])
    for invalid in (None, True, False, '5300', nan, inf, -inf):
        case('age','wait',[a,dict(b,audit_at=invalid),c])
        case('age','wait',[a,b,dict(c,audit_at=invalid)])
    case('repeat','wait',[a,point(5000,20),c])
    case('repeat','stable',[a,b,point(5300.0,10),c])
    case('repeat','stable',[a,b,point(5300,121,safe=False),c])
    case('repeat','stable',[a,b,point(5300,11,depth=10,price=1),c])
    for k,x in [('top',20.0),('largest',4.0),('mint_disabled',1),
                ('freeze_disabled',1),('safe',1),('top',21),('safe',False)]:
        case('repeat','wait',[a,b,point(5300,10,**{k:x}),c])
    case('repeat','wait',[dict(a,safe=False),b,point(5300,10,top=21),c])
    case('priority','wait',[dict(a,safe=False),c])
    case('priority','incomplete',[dict(a,top=None),dict(b,safe=False),c])
    case('priority','authority',[dict(a,safe=False),dict(b,top=None),c])
    case('priority','authority',[dict(a,mint_disabled=None,safe=False,largest=None),b,c])
    # Insertion order determines the first bad reading. Audit time determines endpoints.
    case('priority','incomplete',[point(5020,top=None),point(5000,40,safe=False),c])
    case('priority','top',[point(5020),point(5000,40,top=19),c])
    for flags in product((None,False,True,0,1),repeat=3):
        fields=dict(zip(('mint_disabled','freeze_disabled','safe'),flags))
        want='authority' if any(x is False for x in flags) else ('stable' if all(x is True for x in flags) else 'incomplete')
        case('flags',want,[a,dict(b,**fields),c])
    for k in ('top','largest'):
        for x in (None,'1',0,-1,1e-13,True,False,nan,inf,-inf):
            case('values','incomplete',[a,dict(b,**{k:x}),c])
    for top,large,want in [(100,100,'stable'),(100.01,1,'incomplete'),(20,21,'incomplete'),
                            (1e-12,1e-12,'stable'),(90,89,'stable')]:
        case('values',want,[a,dict(b,top=top,largest=large),c])
    case('values','stable',[a,b,point(5600,top=3,largest=1)])
    # Use a high-precision Decimal oracle, including neighboring representable float values.
    with localcontext() as ctx:
        ctx.prec=60
        for x,y in ((20,4),(10.1,2.1),(25.35,3.02),(73.39,12.71),(0.5,0.05),(1e-12,1e-12)):
            top=Decimal(str(x))+Decimal('.50')
            largest=Decimal(str(y))+Decimal('.25')
            near=lambda v:[nextafter(float(v),-inf),float(v),nextafter(float(v),inf)]
            for u,v in product(near(top),near(largest)):
                high=Decimal(str(u))>top
                big=Decimal(str(v))>largest
                want='both' if high and big else 'largest' if big else 'top' if high else 'stable'
                case('decimal_edges',want,[point(5000,top=x,largest=y),b,point(5600,top=u,largest=v)])
    with localcontext() as ctx:
        ctx.prec=2
        case('ambient_precision','both',[a,b,point(5600,top=20.500000000000004,largest=4.250000000000001)])
    require(set(expected)==set('wait authority incomplete stable top largest both'.split()))
    require(digest(code)==PIN)
    return dict(method=PIN,test=digest(Path(__file__)),cases=sum(checks.values()),
                groups=dict(checks),outputs=dict(expected),synthetic_only=True)

if __name__=='__main__':
    require(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site)
    result=test()
    path=HERE/'Synthetic.json'
    raw=(json.dumps(result,sort_keys=True,indent=2)+'\n').encode()
    if not path.exists():
        with path.open('xb')as f:f.write(raw)
    require(path.read_bytes()==raw)
    print(result,digest(path))
