"""PIP-91. Public decision coverage. Never store rows or seek a replacement price."""
from pathlib import Path
from decimal import Decimal as D
from collections import Counter
import sys,time
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'screen_size'))
import measure as base
day,lib,lot=base.day,base.library,base.lot
check=day.check
SOURCE='42977f943f97585b44521957d9d50aa62199b4094cf00d66991483e0151ba828'
DELAYS={'quarter':(900,1800),'late':(2700,3300)}
CAUSES=day.gate.DEFER|{'verified_full','quote_unavailable','other_quote_issue','unknown'}
LABELS=set('absent anchor_history anchor_tie anchor_quote anchor_scale later_tie cycle later_history later_quote unordered later_scale larger smaller sale_time exact'.split())

def method():
    base.verify(SOURCE)
    return dict(parent=SOURCE,files={k:day.sha(day.blob(HERE/k))for k in ('Plan.md','report.py','test.py')})
def guard(pin):
    v=day.confirmed(HERE/'Design.json',pin)
    check(type(v['at'])is int and v['at']<lib.PERIODS[2][0] and v['method']==method())
def save(name,obj):
    p=HERE/name
    check(p.resolve()==p and p.parent==HERE)
    packet=day.reader.enc(obj)+b'\n'
    if not p.exists():
        with p.open('xb')as f:f.write(packet)
    check(day.blob(p)==packet,'different report exists')
    return day.sha(packet)
def grade(records,anchor,visit,lo,hi):
    if visit is None:return 'absent'
    check(anchor['pool']==visit['pool'])
    t=D(str(anchor['at']))
    check(lo<=D(str(visit['at']))-t<=hi)
    if not anchor['clean']:return 'anchor_history'
    if sum(v['at']==anchor['at']for v in records)!=1:return 'anchor_tie'
    x,y=anchor['lot'],visit['lot']
    if x is None or anchor['quote_kind']!='bound':return 'anchor_quote'
    if x['scale']is None:return 'anchor_scale'
    if sum(v['at']==visit['at']for v in records)!=1:return 'later_tie'
    if visit['cycle']<=anchor['cycle']:return 'cycle'
    if not visit['clean']:return 'later_history'
    if y is None or visit['quote_kind']!='bound':return 'later_quote'
    if y['buy']<=t:return 'unordered'
    if y['scale']!=x['scale']:return 'later_scale'
    if y['units']>x['units']:return 'larger'
    if y['units']<x['units']:return 'smaller'
    if not lo<=y['sale']-t<=hi:return 'sale_time'
    return 'exact'

def count(reader,visits,group,start,lo,hi):
    labels='original missing first visits availability'.split()
    counters={name:Counter() for name in labels}
    n=rescued=0
    for records in visits.values():
        q=lot.choices(reader,records,group,start)
        if q is None:continue
        n+=1
        code=lot.compare(records,q,lo,hi)['outcome']
        counters['original'][code]+=1
        seq=[y for y in records if lo<=D(str(y['at']))-D(str(q['at']))<=hi]
        grades=[grade(records,q,y,lo,hi) for y in seq]
        first=grades[0]if seq else'absent'
        counters['first'][first]+=1
        counters['visits'].update(grades)
        mark='first'if first=='exact'else'later_only'if'exact'in grades else'none'
        counters['availability'][mark]+=1
        if code=='later_quote':
            check(seq and not seq[0]['lot'] and first!='exact')
            counters['missing'][seq[0]['quote_state']]+=1
            rescued+=int(mark=='later_only')
    out=dict(n=n,rescued=rescued,**{key:dict(v)for key,v in counters.items()})
    validate(out)
    return out

def validate(g):
    day.fixed_only(g)
    a,o,v,f,m=map(Counter,[g[x]for x in ['availability','original','visits','first','missing']])
    n=g['n']
    check(sum(a.values())==sum(f.values())==sum(o.values())==n and sum(m.values())==o['later_quote'])
    check(set(a)<={'first','later_only','none'} and set(o)<=lib.LOST|lib.PEERS and set(m)<=CAUSES)
    check((set(f)|set(v))<=LABELS and not v['absent'] and all(v[k]>=f[k]for k in f if k!='absent'))
    check(a['first']==f['exact'] and a['first']+a['later_only']<=v['exact'])
    check(g['rescued']<=min(o['later_quote'],a['later_only']))
    check(a['none']>=f['absent'] and a['none']>=o['later_quote']-g['rescued'])
    check(f['exact']<=sum(o[k]for k in ('same_bound_covers','same_bound_unproven','same_outside')))

def linked(i,source):
    a,b=lib.PERIODS[i]
    check(time.time()>=b+30)
    ref=day.confirmed(lib.BASE/('Pair-%d.json'%i),source)
    check(ref['pin']==base.LOT and ref['index']==i and ref['start']==a and ref['end']==b)
    return ref['outcome']
def take(i,pin,source):
    check(0<=i<10 and not(HERE/f'Gap-{i}.json').exists())
    guard(pin)
    base_result=linked(i,source)
    a,b=lib.PERIODS[i]
    reader=day.gate.visits()
    parse=reader.parse;aliases=base.constants()
    def add(raw):
        v=base.prices.decorate(raw,lambda q:lot.item(parse,q),aliases)
        v['quote_state']=day.gate.quote_state(raw['evidence'])
        return v
    reader.parse=add
    rows,bad=reader.source(a,b)
    compare=lib.compare(reader,rows,bad.copy(),a,b)
    check(day.reader.enc(base_result)==day.reader.enc(compare),'original denominator unavailable')
    visits,_=lot.prepare(reader,rows,bad,a,b)
    groups={k:{label:count(reader,visits,k,a,*lag)for label,lag in DELAYS.items()}for k in lib.GROUPS}
    for k,v in groups.items():
        for label,q in v.items():
            check(q['original']==base_result['groups'][k]['checks'][label]['counts'])
    guard(pin)
    check(base_result==linked(i,source))
    doc=dict(index=i,pin=pin,source=source,groups=groups)
    print('gap',i,save(f'Gap-{i}.json',doc))
    show(groups)
def show(groups):
    if groups is None:return
    for label,x in groups['approved'].items():
        print(label,x['n'],x['first'],x['missing'],x['availability'],'later_after_missing',x['rescued'])
def total(n,pin,ids):
    check(n in (5,10)and len(ids)==n and time.time()>=lib.PERIODS[n-1][1]+30)
    guard(pin)
    missing=[];first=[];other=[]
    for i,h in enumerate(ids):
        p=HERE/f'Gap-{i}.json'
        if h=='missing':
            check(not p.exists())
            missing.append(i)
            continue
        q=day.confirmed(p,h)
        check(q['pin']==pin and q['index']==i)
        parent=linked(i,q['source'])
        for k,v in q['groups'].items():
            for j,d in v.items():
                validate(d)
                check(d['original']==parent['groups'][k]['checks'][j]['counts'])
        (first if i<2 else other).append(q['groups'])
    def combine(data):
        if not data:return None
        r=lib.merge(data)
        for k,v in r.items():
            for g in v.values():validate(g)
        return r
    doc=dict(pin=pin,n=n,inputs=ids,missing=missing,early=combine(first),fresh=combine(other))
    print('total',n,save(f'Total-{n}.json',doc))
    for name in ('early','fresh'):
        print(name)
        show(doc[name])

if __name__=='__main__':
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__ and sys.version_info[:2]==(3,12))
    argv=sys.argv[1:]
    if argv==['seal']:
        t=int(time.time());check(t<lib.PERIODS[2][0])
        print('seal',save('Design.json',dict(at=t,method=method())))
    elif argv[0]=='take' and len(argv)==4:take(int(argv[1]),*argv[2:])
    elif argv[0]=='total':total(int(argv[1]),argv[2],argv[3:])
    else:raise ValueError('arguments')
