"""Fictional histories only. Exercise both choice algorithms without ledgers or archive reads."""
from datetime import date,timedelta
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

HERE=Path(__file__).resolve().parent
FUNDS="XLB XLE XLF XLI XLK XLP XLU XLV XLY".split()


def fixed(path,pin):
    if sha256(path.read_bytes()).hexdigest()!=pin:
        raise ValueError("program changed")
    return run_path(str(path))


def calendar(n):
    # Artificial weekday labels for this timing proof, not a trading calendar.
    end=date(2015,12,31)
    days=[]
    while len(days)<n-1:
        if end.weekday()<5:
            days.append(end.isoformat())
        end-=timedelta(days=1)
    return days[::-1]+["2016-01-04"]


def vectors(n,events):
    path=[[F(100)]*9]
    for i in range(1,n):
        changes=events.get(i,{})
        path.append([x*F(100+changes.get(k,0),100) for k,x in enumerate(path[-1])])
    return path


def check():
    lead=fixed(HERE.parent/"simulate.py","8dea9692d1324b23d3fc65bbae5f52b41e784d0e099b86eb8a842f4807438513")
    critic=fixed(HERE/"check.py","f309788b57f3d09ff09245b6077b80ba100491420142e0825893885bfbc8fcc4")
    assert lead["FUNDS"]==FUNDS and list(critic["SECTORS"])==FUNDS
    jointly={20:dict.fromkeys(range(4),-4),25:{8:-60}}
    for i in range(4,8):
        jointly[17+i]={j:(-6 if i==j else 2) for j in range(4,8)}
    sudden=dict.fromkeys(range(4),-80)
    fixtures=[
        ("joint",254,jointly,FUNDS[4:8]),
        ("tie",254,{},FUNDS[:4]),
        ("oldest_included",254,{1:sudden},FUNDS[4:8]),
        ("oldest_expired",255,{1:sudden},FUNDS[:4]),
        ("oldest_after_slide",255,{2:sudden},FUNDS[4:8]),
        ("signal_crash",254,{252:sudden},FUNDS[4:8]),
        ("entry_crash",254,{253:sudden},FUNDS[:4]),
        ("signal_then_entry",254,{252:sudden,253:dict.fromkeys(range(4,8),-90)},FUNDS[4:8]),
    ]
    results={}
    for label,n,events,expect in fixtures:
        dates=calendar(n)
        path=vectors(n,events)
        found=lead["decisions"](dates,path)
        independent=critic["make_signals"]([(d,dict(zip(FUNDS,v))) for d,v in zip(dates,path)])[0]
        expected=[dict(month="2016-01",signal_end="2015-12-31",selected=expect)]
        if found!=expected or independent!=expected:
            raise AssertionError((label,found,independent,expected))
        results[label]=expect
    a=vectors(254,jointly)
    moves=[[q/p-1 for p,q in zip(before,after)] for before,after in zip(a,a[1:-1])]
    minima=[min(r[i] for r in moves) for i in range(9)]
    solo=sorted(range(9),key=lambda i:(-minima[i],i))[:4]
    def floor(group):
        return min(sum(day[i] for i in group) for day in moves)/4
    assert len(moves)==252 and solo==list(range(4))
    assert floor(solo)==F(-1,25) and floor(range(4,8))==0
    rejected=[]
    for name,fn,args in (
        ("lead",lead["decisions"],(calendar(253),vectors(253,{}))),
        ("critic",critic["make_signals"],(list(zip(calendar(253),[dict(zip(FUNDS,v)) for v in vectors(253,{})])),)),
    ):
        try:
            fn(*args)
        except ValueError:
            rejected.append(name)
        else:
            raise AssertionError(name+" used a short history")
    return dict(synthetic=True,orders=0,selection_cases=len(results),expected=results,
                insufficient_rejected=rejected,individually_sorted=[FUNDS[i] for i in solo],
                individual_basket_worst_pct=-4,joint_basket_worst_pct=0)


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True))
