"""Cross-implementation test on a generated clock. No historical input."""
from pathlib import Path
from types import SimpleNamespace as NS
import io,json,runpy
from copy import deepcopy
HERE=Path(__file__).resolve().parent
x=NS(**runpy.run_path(str(HERE/'review.py')))
old=x.load(x.OLD/'replay.py')
H=3600
A,B,C=old.SYMS
def data():
    clocks={k:old.b.Grid(390)for k in old.SYMS}
    for s,g in clocks.items():
        for i in range(390):
            if s==C and i in (32,265):continue
            g.add(i,100,110,100,105)
    for i in (30,60,90,120,180,204,234,264,294,324,354):
        for s in (A,C):clocks[s].l[i-1]=99
        clocks[B].c[i-1]=clocks[B].h[i-1]=125
        if i in (30,60,90,204,234):
            for s in (A,B):clocks[s].l[i+1]=1
    return clocks

def exercise():
    feed=data()
    windows={'continuous':(30*H,390*H),'first':(30*H,204*H),'second':(204*H,390*H)}
    doc=x.generate(feed,windows,origin=0)
    assert doc['checks']['accounts']==48 and doc['checks']['pairs']==24
    assert any(a['first_42'] is not None for a in doc['accounts'].values())
    signals=old.tape(feed)
    matched=0
    for key,a in doc['accounts'].items():
        if not key.endswith('/fixed'):continue
        w,c,r,_=key.split('/')
        start,end=windows[w]
        b=old.simulate(feed,signals,start//H,end//H,c,r,'all',origin=0)
        assert x.encoded(x.original(a))==x.encoded(b)
        matched+=1
    assert matched==24
    expected=doc['accounts']
    def verify(candidate):
        return x.stream_compare(io.StringIO(json.dumps(candidate)),expected)
    test=deepcopy(doc)
    test['unknown']='x'*67000
    k='continuous/standard/recovery/fallback'
    test['accounts'][k]['extra']=True
    result=verify(test)
    assert result['trades']==doc['checks']['trades_audited']
    count=0
    for path,value in [
        (['trades',0,'debit'],1),(['trades',0,'ticket'],42),(['trades',0,'cash_before'],0),
        (['trades',0,'duration'],True),(['trades',0,'net'],None),(['trades',0,'reason'],'time'),
        (['trades'],[]),(['first_42'],None),(['crossings'],True),
        (['later_62'],False),(['sizes','42','tested'],-1),(['status'],'unresolved')]:
        bad=deepcopy(doc)
        obj=bad['accounts'][k]
        for label in path[:-1]:obj=obj[label]
        obj[path[-1]]=value
        try:verify(bad)
        except ValueError:count+=1
        else:raise AssertionError(path)
    for extra in (True,False):
        bad=deepcopy(doc)
        if extra:bad['accounts']['extra']={}
        else:del bad['accounts'][k]
        try:verify(bad)
        except ValueError:count+=1
        else:raise AssertionError('coverage')
    return dict(generated_paths=48,old_clock_agreements=matched,changed_contracts_rejected=count,multi_chunk=True)
if __name__=='__main__':print(exercise())
