"""Descriptive pause shift, independent diagnostic only. Impossible future flags allowed."""
import sys,datetime,io,csv,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import HERE,raw,sha,report,encode,check,load,D
from release import identities
from replay import Book,FrozenExit,RANGES,limits,pack,KEYS
from rank import signals,Leaders,select
from collections import deque
from fractions import Fraction as Q
from datetime import date
PLAN='3fea4d0fa9a84368ffbc21c165836ea35c6169efe344686b006a9988d00ebf2d'
MAIN='669e61c5fbf37e762ac8d81f9e474bfab87080abd3243266db2eb8a507695e7b'
def stamp():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()
def inputs():
    check(sha(raw(HERE.parent/'Pauses.md'))==PLAN,'shift protocol')
    check(sha(raw(HERE/'Release.json'))==sha(identities())==MAIN,'original release changed')
    return dict(plan=PLAN,study=MAIN,script=sha(raw(HERE/'timing.py')))
def mask(lookup,offset):
    active=deque(row.certified for row in lookup.values())
    active.rotate(offset)
    return {day:orig._replace(certified=rotate) for (day,orig),rotate in zip(lookup.items(),active,strict=True)}
def tests():
    sample={}
    for j in range(4):
        sample[j]=Leaders({},(),(),j==1,{'ETH':Q(4+j),'BTC':Q(6)})
    for i in range(4):
        shifted=mask(sample,i)
        check(list(k for k,v in shifted.items()if v.certified)==[(i+1)%4],'wrong direction')
        for j in sample:
            check(shifted[j].returns==sample[j].returns,'moved rank')
            check(select(shifted[j],'matched')==(select(sample[j],'all') if shifted[j].certified else None),'mask')
    check(mask(sample,4)==sample,'period')
def seal():
    tests()
    print(report('TimingSeal.json',encode(dict(at=stamp(),pins=inputs()))))
def replay(pin,other):
    tests()
    t=stamp()
    sealed=raw(HERE/'TimingSeal.json')
    check(sha(sealed)==pin and json.loads(sealed)['pins']==inputs(),'drift')
    check(len(other)==64 and all(d in '0123456789abcdef' for d in other),'lead pin')
    records={n:list(csv.reader(io.StringIO(raw(HERE/n).decode('ascii'))))[1:] for n in KEYS}
    original={r[0]:int(r[5]) for r in records['Summary.csv']}
    data=load()
    minimum=limits()
    grid=signals(data)
    lo,hi=RANGES['later']
    rows={d:grid(d) for d in data if d.weekday()==0 and lo<=d<=hi-6*D}
    check(len(rows)==152 and sum(not f.certified for f in rows.values())==23,'mask length')
    out=[]
    summary={}
    for cost in (20,50):
        base='later/'+str(cost)+'/'
        code=base+'matched'
        net=[]
        for k in range(152):
            shifted=mask(rows,k)
            def lookup(d,skip):
                check(not skip and d in rows,'calendar')
                return shifted[d]
            book=Book(data,lookup,minimum,code)
            try:
                book.run()
            except FrozenExit as err:
                check(k!=0,'unshifted path changed')
                _,day,c,action,gross,prior,limit=err.args
                why='minimum' if gross<minimum[c] else 'volume'
                out.append((cost,k,'blocked','','','',day,c,why))
                continue
            if k==0:
                tables={'Daily.csv':book.history,'Weekly.csv':book.triggers,
                         'Sales.csv':book.sales,'Summary.csv':[book.summary]}
                for n,records_in_case in tables.items():
                    check([[str(x) for x in v] for v in records_in_case]==[r for r in records[n]if r[0]==code],
                          'original changed '+n)
            else:
                net.append(book.summary[5])
            out.append((cost,k,'complete',len(book.sales),book.summary[4],book.summary[5],'','',''))
        v=sorted(net)
        n=len(net)
        summary[str(cost)]=dict(complete=n,blocked=151-n,original=original[code],all_weeks=original[base+'all'],
              at_least_matched=sum(x>=original[code] for x in net),beat_all=sum(x>original[base+'all'] for x in net),
              median_micro=str(Q(v[n//2]+v[(n-1)//2],2)) if n else None)
    packed=pack('bp,offset,state,sales,cost,net,day,name,reason',out)
    check(json.loads(sealed)['pins']==inputs(),'changed during score')
    v=report('Timing.csv',packed)
    result=dict(own=pin,lead=other,summary=summary,started=t,ended=stamp(),data=v)
    if (HERE/'TimingResult.json').exists():
        old=json.loads(raw(HERE/'TimingResult.json'))
        check(all(old[k]==result[k] for k in ('own','lead','summary','data')),'shift drift')
        result=old
    print(report('TimingResult.json',encode(result)),summary)
if __name__=='__main__':
    if sys.argv[1:]==['seal']:seal()
    elif len(sys.argv)==4 and sys.argv[1]=='score':replay(*sys.argv[2:])
    else:raise ValueError('seal or score + reviewer pin + lead pin')
