"""Daily interval enumeration and an independent optimum by suffix recursion."""
import bisect,collections,csv,datetime,io,json,sys,unittest
from pathlib import Path
OUT=Path(__file__).resolve().parent
sys.path.insert(0,str(OUT.parent))
from tape import panel, blob, sig, check, need, CLOCK
from journal import build,windows
LEAD=OUT.parent.parent
PLAN='47ac0f98d3fbe09a642be8469e902bb5a6ec5cd5244f6cc86b4836828410387a'
ORIGINAL='8edc3b1cc63244ccff9574e63f5f8793f91f56d7bbd0dd219608b9b8338a4da9'
SEAL='0107638deab5dac513af7c8528b695c1e6d53b520f73c6c8cdbb7146357c42de'

def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def store(n,raw):
    f=OUT/n
    need(f.resolve()==f and f.parent==OUT)
    if not f.exists():
        with f.open('xb') as out:out.write(raw)
    need(blob(f)==raw)
    return sig(raw)
def obj(n,t):
    return store(n,(json.dumps(t,sort_keys=True,separators=(',',':'))+'\n').encode('ascii'))
def venue():
    check(LEAD/'CountPlan.md',PLAN)
    files=json.loads(check(OUT.parent/'Seal.json',SEAL))['frozen']['files']
    for n in ('journal.py','tape.py'):check(OUT.parent/n,files[n])
    receipt=json.loads(check(OUT.parent/'Independent.json',ORIGINAL))['record']['digests']
    csvs=csv.DictReader(io.StringIO(check(OUT.parent/'Accounts.csv',receipt['Accounts.csv']).decode('ascii')))
    return {(r['period'],r['bp']):int(r['sales'])for r in csvs if r['case']=='keep'}

def alone(symbol,history,opening,stop,rank):
    barrier=17*history[opening].open
    for j in range(opening,stop):
        bar=history[j]
        if j>opening:
            if bar.open*20<=barrier:return opening,j,'gap'
            if j in rank and symbol not in rank[j][:5]:return opening,j,'rank'
        if bar.low*20<=barrier:return opening,j,'stop'
    return opening,stop-1,'end'

def best(entries):
    starts=[a for a,b,r in entries]
    need(all(y>x for x,y in zip(starts,starts[1:])))
    v=[0]*(len(entries)+1)
    farther={}
    for i in reversed(range(len(entries))):
        _,end,_=entries[i]
        j=bisect.bisect_right(starts,end)
        need(j>i)
        farther[i]=j
        v[i]=max(v[i+1],1+v[j])
    chosen=[]
    i=0
    while i<len(entries):
        if v[i]==v[i+1]:i+=1
        else:
            chosen.append(entries[i])
            i=farther[i]
    need(len(chosen)==v[0] and all(lo>prev for (_,prev,_),(lo,_,_) in zip(chosen,chosen[1:])))
    cuts=[]
    for a,b,_ in sorted(entries,key=lambda e:e[1]):
        if not cuts or a>cuts[-1]:cuts.append(b)
    need(len(cuts)==v[0])
    common=[]
    for a,b,_ in entries:
        d=cuts[bisect.bisect_left(cuts,a)]
        need(a<=d<=b)
        common.append(d)
    need(len(set(common))==v[0])
    return chosen,common

def test():
    for pairs,count in [([],0),([(1,1),(2,2)],2),([(2,5),(5,5),(6,7)],2),([(1,10),(2,2),(3,3),(4,4)],3),([(1,10),(2,9),(3,8)],1)]:
        entries=[(a,b,'x') for a,b in pairs]
        chosen,common=best(entries)
        need(len(chosen)==len(set(common))==count)
    import itertools
    for stops in itertools.product(*(range(i,6) for i in range(5))):
        entries=[(i,b,'')for i,b in enumerate(stops)]
        candidates=[a for n in range(6)for a in itertools.combinations(entries,n)]
        optimum=max(len(a) for a in candidates if all(x[1]<y[0] for x,y in zip(a,a[1:])))
        need(len(best(entries)[0])==optimum)
    return 5+720

def freeze():
    actual=venue()
    need(len(actual)==150)
    return dict(script=sig(blob(OUT/'count.py')),plan=PLAN,scope=sig(blob(OUT/'Design.md')),prior=ORIGINAL,interval_fixtures=test())

def score(pin,redo):
    need(json.loads(check(OUT/'Seal.json',pin))['frozen']==freeze())
    if not redo:
        need(not (OUT/'Start.json').exists())
        obj('Start.json',dict(pin=pin,at=now()))
    need(json.loads(blob(OUT/'Start.json'))['pin']==pin)
    actual=venue()
    p=panel()
    jobs=build(p)
    totals=[['period','candidates','upper','actual20','actual50']]
    intervals=[['period','symbol','buy','sell','reason','witness']]
    picks=[['period','symbol','buy','sell','reason']]
    for scope,(a,b) in windows().items():
        clocks={t:names for t,names in jobs.items() if a<=t<=b-7}
        candidates=collections.defaultdict(list)
        for t,names in clocks.items():
            if len(names)>=6:
                for k in names[:3]:
                    candidates[k].append(alone(k,p[k],t,b,clocks))
        estimate=visits=0
        for k in sorted(candidates):
            trials=candidates[k]
            chosen,cover=best(trials)
            estimate+=len(chosen)
            visits+=len(trials)
            for (x,y,r),w in zip(trials,cover,strict=True):
                intervals.append([scope,k,CLOCK[x],CLOCK[y],r,CLOCK[w]])
            for x,y,r in chosen:
                picks.append([scope,k,CLOCK[x],CLOCK[y],r])
        counts=[actual[scope,fee]for fee in ('20','50')]
        need(visits>=estimate>=max(counts))
        totals.append([scope,visits,estimate,*counts])
    info={}
    for f,rows in (('Count.csv',totals),('Intervals.csv',intervals),('FeasiblePerName.csv',picks)):
        buf=io.StringIO(newline='')
        csv.writer(buf,lineterminator='\n').writerows(rows)
        if redo:need((OUT/f).is_file())
        info[f]=dict(rows=len(rows)-1,digest=store(f,buf.getvalue().encode('ascii')))
    receipt=dict(outputs=info,seal=pin,start=sig(blob(OUT/'Start.json')))
    if not redo:print('scored',obj('Receipt.json',dict(at=now(),record=receipt)))
    need(receipt==json.loads(blob(OUT/'Receipt.json'))['record'])
    print(info)

if __name__=='__main__':
    need(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__)
    if sys.argv[1:]==['seal']:
        need(not (OUT/'Seal.json').exists())
        print('locked',obj('Seal.json',dict(frozen=freeze(),at=now())))
    else:
        need(sys.argv[1] in ('score','repeat'))
        score(sys.argv[2],sys.argv[1]=='repeat')
