"""Fixed market context, unavailable to buy. This first stage does not compute cash results."""
from pathlib import Path
import sys
from itertools import combinations
sys.path.insert(0,str(Path(__file__).resolve().parent))
from decide import *
SETS=('full',*v.TICKERS,'TAO+ZEC')
HIST=('early','later')
def inputs():
    assert source_pins()==data(DIR/'Choice-method.json')
    assert hashed(DIR/'Choices.json')=='7bdaf5692e663f6916ecd00ddd54e6e339e4dc4dec0a7c1f9578b4bd63147098'
    assert data(DIR/'Choices.json')['lists']==hashed(DIR/'Choices.csv')
    return {name:hashed(DIR/name) for name in ('Choices.json','Availability.md','availability.py','Choice-method.json')}
def full():
    controls=defaultdict(dict)
    for row in rows(DIR/'Choices.csv'):
        d=controls[row['period']]
        assert row['decision_utc'] not in d
        d[row['decision_utc']]=row['plurality']
    assert tuple(controls)==HIST
    return controls
def compute(p,path,baseline):
    dates=calendar(PERIODS[p])
    matrix=raw(path)
    selectors=[WEEK,*sorted(k for k in matrix if k.startswith('ideas/'))]
    assert len(selectors)==9 and all(list(matrix[k])==dates for k in selectors)
    votes=[[matrix[k][t] for k in selectors] for t in dates]
    assert list(baseline)==dates
    results={}
    for name in SETS:
        blocked=set(name.split('+'))if name!='full'else set()
        assert blocked<=set(v.TICKERS)
        choices=[]
        for line in votes:
            main,*others=[s if s not in blocked else ''for s in line]
            elected=select(main,others)[1]
            assert elected not in blocked
            choices.append(elected)
        results[name]=choices
        if name=='full':assert list(baseline.values())==choices
    return dates,results
def make(save):
    method=inputs()
    controls=full()
    schedules,outputs,comparisons=[],[],[]
    for p,file in zip(HIST,(DIR/'Earlier.csv',HERE/'Nominations.csv'),strict=True):
        dates,groups=compute(p,file,controls[p])
        seen={}
        sets={}
        for name,seq in groups.items():
            pairing=list(zip(groups['full'],seq,strict=True))
            changes=[(a,b) for a,b in pairing if a!=b]
            new=sum(1 for a,b in changes if not a)
            alternate=sum(1 for a,b in changes if a and b)
            abstained=sum(1 for a,b in changes if not b)
            assert len(changes)==new+alternate+abstained
            assert all(not a or a in name.split('+') for a,b in changes)
            sets[name]={(i,s)for i,s in enumerate(seq) if s}
            digest=sha(','.join(seq).encode('ascii'))
            source=seen.get(digest,'')
            if source:assert groups[source]==seq
            seen[digest]=name
            schedules.append(dict(period=p,omitted=name,reviews=len(seq),nominations=len(sets[name]),changed=len(changes),
                  new_from_tie=new,lost=alternate+abstained,alternate=alternate,abstained=abstained,sha256=digest,reused=source))
            if name!='full':
                outputs.extend(dict(period=p,omitted=name,decision_utc=t,symbol=s)for t,s in zip(dates,seq,strict=True))
        for a,b in combinations(sets,2):
            hits=len(sets[a]&sets[b])
            total=len(sets[a]|sets[b])
            assert total
            comparisons.append(dict(period=p,left=a,right=b,shared=hits,union=total,shared_check=int(100*hits>=95*total)))
    assert len(outputs)==28672 and len(comparisons)==72 and len(schedules)==18
    payload=dict(inputs=method,files={k:keep(DIR/k,table(seq),save)for k,seq in (
        ('Availability-schedules.csv',schedules),('Availability-choices.csv',outputs),('Availability-pairs.csv',comparisons))})
    key=keep(DIR/'Availability-inputs.json',pack(payload),save)
    print(key,len(outputs),sum(q['shared_check']for q in comparisons),sum(bool(r['reused'])for r in schedules))
    for r in schedules:
        if r['omitted']in('ZEC','TAO+ZEC'):print(*list(r.values())[:9])
    print(payload['files'])
if __name__=='__main__':
    command,=sys.argv[1:]
    assert command in ('save','verify')
    make(command=='save')
