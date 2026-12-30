"""PIP-189 updated contract including Fixed.json. No real inputs."""
import hashlib
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
sys.path.insert(0,str(HERE))
if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and
        sys.flags.no_site and sys.dont_write_bytecode):
    raise SystemExit("Requires Python 3.12 -I -S -B")

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

old='89921193cd8c1461857e8aa9f74d11687faed6b4865dc809781141923960e311'
assert digest(HERE/'scenarios.py')==old
import scenarios as spec

def membership():
    # Check each individual label in isolation before constructing multi-family conflicts.
    cases=0
    expected={1:0,2:1,3:2,4:2,5:0,6:2,7:0,8:1,9:1,10:0,12:2}
    for total in range(4,8):
        for positive in range(total+1):
            for number in range(1,13):
                intended=expected.get(number,0 if positive/total>=.6 else
                                      1 if positive/total<=.4 else None)
                winners=[None]*3
                if intended is not None:
                    winners[intended]='A'
                solo=spec.rank({number:'A'},total,positive)
                assert solo['winners']==winners
                assert solo['family'] is solo['raw'] is None and not solo['raw_tie']
                assert solo['raw_count']==int(intended is not None)
                assert spec.rank({number:'A'},total,positive,held={'A'})['winners']==[None]*3
                cases+=1
    # Four out of seven lies inside the abstention band. Holding the three
    # nonpositive names cannot turn four out of seven into four out of four.
    hold=spec.rank({1:'A',11:'A'},7,4,held={'E','F','G'})
    assert hold['raw_count']==1 and hold['raw'] is None
    assert spec.rank({1:'A',11:'A'},4,4)['raw']=='A'
    return {'individual_memberships':cases,'middle_with_three_held':'adaptive abstains'}


def fixed(rows):
    """Rows (D, original principal, event hour, unrounded sale ratio or None).

    No choice is changed. A null ratio identifies the first missing clock of
    that specific order. Check the halted histories using strict prefix sums.
    """
    assert rows==sorted(rows) and len(set(d for d,*_ in rows))==len(rows)
    closes=[(h,spec.delta(p,r,True)) for d,p,h,r in rows if r is not None]
    def prefix(t):
        done=[amt for h,amt in closes if h<t]
        return sum(done),len(done)
    first_missing=min(((h,d) for d,p,h,r in rows if r is None),default=None)
    for decision,p,_,_ in rows:
        if first_missing and first_missing[0]<=decision:
            break
        equity=8000000+prefix(decision)[0]
        locked=sum(q+12400 for start,q,h,_ in rows if start<decision<=h)
        debit=p+12400
        if debit>min(equity//10,equity-locked,820000):
            return dict(net=None,sales=prefix(decision)[1],reason='budget',decision=decision)
    if first_missing:
        hour,origin=first_missing
        return dict(net=None,sales=prefix(hour)[1],reason='missing',decision=origin)
    return dict(net=sum(v for h,v in closes),sales=len(closes),reason=None,decision=None)


def controlled():
    cap=620000
    sales=[(i,cap,i+1,.85) for i in range(0,102,6)]
    denied=fixed(sales)
    assert denied==dict(net=None,reason='budget',sales=16,decision=96)
    settled=fixed(sales[:16])
    assert settled==dict(net=-1770512,reason=None,sales=16,decision=None)
    # A time sale and two missing observations at hour 25. One earlier stop.
    overlap=[(0,cap,25,1.5),(6,cap,25,None),(12,cap,13,.85),(24,cap,25,None)]
    same=fixed(overlap)
    assert same==dict(net=None,sales=1,reason='missing',decision=6)
    assert fixed(overlap[:-1])==same
    assert fixed([(0,cap,25,None)]+overlap[1:])['decision']==0
    assert fixed([(0,cap,1,None)])==dict(net=None,reason='missing',sales=0,decision=0)
    # A gap sale, 13 ordinary stops, one held lot and one stop leave a
    # standard 62-cent ticket feasible at D=96 while higher cost blocks it.
    tricky=[(0,cap,2,.72)]+sales[1:14]+[(84,cap,96,None),sales[15],sales[16]]
    votes={t:spec.nominate('B' if t==84 else 'A') for t,p,h,r in tricky}
    bars={('A',h):(100,85) for d,p,h,r in tricky if r==.85}
    bars.update({('A',2):(72,72),('B',96):(None,None)})
    std=spec.ledger(votes,bars,126)
    assert std['reviews'][96][2:4]==('ordered',cap) and std['events'][96][0]=='frozen_pending'
    collision=fixed(tricky)
    assert collision==dict(net=None,reason='missing',sales=15,decision=84)
    shifted=tricky[:14]+[(84,cap,97,None)]+tricky[15:]
    later=fixed(shifted)
    assert later==dict(net=None,reason='budget',sales=15,decision=96)
    return dict(funded_prefix=settled,unfunded=denied,simultaneous=same,
                simultaneous_missing_and_budget=collision,missing_one_hour_later=later)


def run():
    pins=spec.PINS|{'teams/family_pool/Schema.md':'b7c04743e831369c476647060e54f611002429f1b7203da7d42d0b11895e51cd',
                    'teams/family_pool/critic/scenarios.py':old}
    for name,h in pins.items():
        assert digest(LAB/name)==h,name
    record=dict(sources=pins,program=digest(Path(__file__)),synthetic_only=True,
                first_failure=digest(HERE/'Initial.txt'),correlation=spec.checks(),
                chronology=spec.tests(),ranking=spec.ranking_checks(),membership=membership(),
                simultaneous=spec.timing_checks(),unresolved=spec.gaps(),
                budget=spec.budget_checks(),fixed=controlled())
    payload=(json.dumps(record,sort_keys=True,indent=2)+'\n').encode('ascii')
    dst=HERE/'Proof-2.json'
    if not dst.exists():
        with dst.open('xb') as out:
            out.write(payload)
    assert dst.read_bytes()==payload
    print(digest(dst))


if __name__=='__main__':
    run()
