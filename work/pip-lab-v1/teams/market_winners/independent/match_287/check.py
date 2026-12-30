"""Independent post-result calendar comparison based on ratios of endpoint values."""
from decimal import Decimal as D
from statistics import median
from pathlib import Path
from datetime import datetime, timezone
import json,sys
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from rebuild import read,label,seq,index,LAST,START,PAY,digest

BEGIN, SELECTED, STOP = seq(200001),seq(201601),seq(202606)
I = SELECTED - BEGIN
J = STOP - BEGIN + 1


def receipts():
    files = ['Plan.md','check.py','../../MatchedPlan.md','../Rebuilt.json']
    return {name:digest((HERE/name).read_bytes()) for name in files}


def stats(terminal,n):
    lo,hi = min(terminal),max(terminal)
    return {'n':len(terminal), 'hits':sum(x>=START+PAY*n for x in terminal),
            'losses':sum(x<START for x in terminal),'min':float(lo),'max':float(hi),
            'min_start':label(SELECTED+terminal.index(lo)),
            'max_start':label(SELECTED+terminal.index(hi)),
            'median':float(median(terminal))}


def series(gross, keep):
    account = {}
    for n in [12,16]:
        cost = START*D(998)*keep**n/1002
        results = [cost*gross[a+n]/gross[a] for a in range(I,J-n+1)]
        account[str(n)] = stats(results,n)
        if n == 12:
            account['paired_n'] = len(results)-12
            account['paired_hits'] = sum(min(x,y)>=88000 for x,y in zip(results,results[12:]))
        else:
            assert seq(202503)+15 == STOP
            account['march_2025'] = float(results[-1])
    assert [account['12']['n'],account['16']['n'],account['paired_n']] == [115,111,103]
    return account


def rank(leader,blend):
    # The excess-fee statistic increases strictly with leader/blend gross growth.
    relative = [l/b for l,b in zip(leader,blend)]
    mult = [b/a for a,b in zip(relative,relative[126:])]
    assert len(mult) == 197
    return {'n':len(mult), 'rank':1+sum(m>mult[I] for m in mult),
            'ties':mult.count(mult[I]),'recent':float(1-mult[I]**(-D(1)/126))}


if sys.argv[1:] == ['seal']:
    with (HERE/'Seal.json').open('x',encoding='utf-8') as f:
        json.dump({'utc':datetime.now(timezone.utc).isoformat(),'hashes':receipts()},f,indent=2)
else:
    assert json.loads((HERE/'Seal.json').read_text())['hashes'] == receipts()
    prior = json.loads((HERE.parent/'Rebuilt.json').read_text())
    groups,_ = read(sys.argv[1])
    out = {'cases':{},'drag':{}}
    for table,r in groups.items():
        top = index(1+r[t][-1]/100 for t in range(BEGIN,LAST+1))
        blend = index(1+sum(r[t])/1000 for t in range(BEGIN,LAST+1))
        out['cases'][f'{table}/base/top'] = series(top,D('.999'))
        out['cases'][f'{table}/base/blend'] = series(blend,D('.9998'))
        out['drag'][table] = rank(top,blend)
        assert abs(out['drag'][table]['recent']-prior['drag'][table]['recent']) < 1e-8
    out['utc'] = datetime.now(timezone.utc).isoformat()
    with (HERE/'Result.json').open('x',encoding='utf-8') as f:
        json.dump(out,f,indent=2)
    print(json.dumps(out,indent=2))
