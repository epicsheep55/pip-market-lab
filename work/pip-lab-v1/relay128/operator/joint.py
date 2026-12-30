"""PIP-447. Independent cash and calendar reconciliation on sold histories only."""
import csv, hashlib, io, json, sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal as D
from pathlib import Path

H=Path(__file__).resolve().parent
P=H.parents[1]/'progress50'/'ideas'
T=timedelta(hours=168)
ONE=timedelta(hours=1)
START=datetime(2026,8,19,2)
END=datetime(2026,12,1)
HOURS={24:47,48:61,72:59}
def stamp(s):
    return datetime.strptime(s,'%Y-%m-%dT%H:%MZ')
def total(ledger):
    return [D(8)+sum(v[i] for v in ledger) for i in (1,2,3)]
def audit():
    assert sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
    pins={}
    def read(file):
        raw=file.read_bytes()
        pins[file.relative_to(P).as_posix()]=hashlib.sha256(raw).hexdigest()
        return list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))))
    source={h:read(P/('round'+str(k))/'Sales.csv') for h,k in HOURS.items()}
    cases=read(P/'round61'/'Durations.csv')
    assert len(cases)==24
    output=[]
    overlap=Counter()
    starts=defaultdict(list)
    for case in cases:
        h=int(case['hours'])
        a=case['window']
        group=[r for r in source[h] if all(r[k]==case[k] for k in ('window','feed','micro'))]
        assert len(group)==int(case['sales'])
        cash=D(8); ledger=[];coins=Counter()
        first=datetime(2025,8,1) if a=='full' else datetime(2026,8,1)
        previous=first
        for r in group:
            decision=stamp(r['decision']); opened=stamp(r['entry']); closed=stamp(r['exit'])
            assert first<=decision<opened<=closed<END and previous<=opened
            assert decision+ONE==opened and closed<=opened+h*ONE
            previous=closed
            units=D(r['units']);sell=D(r['sell']);buy=D(r['buy']);debit=D(r['debit']);credit=D(r['credit'])
            minimum=D('0.42')
            net=credit-debit;fees_back=(sell-buy)*units; gross=D(r['gross'])
            assert minimum <= units*buy <= debit <= min(D('.62'),cash/10)
            fixed=D(case['micro'])/1000000
            assert debit==units*buy*D('1.001')+fixed and credit==units*sell*D('.999')-fixed
            assert net==D(r['net']) and net<=fees_back<=gross
            cash+=net;coins[r['symbol']]+=net
            assert cash==D(r['settled'])
            ledger.append((closed,net,fees_back,gross))
            if a=='restart':
                signature=tuple((k,z) for k,z in r.items() if k not in ('window','settled','cap'))
                overlap[h]+=int(any(other['window']=='full' and all(other[k]==z for k,z in signature) for other in source[h]))
        assert cash==D(case['cash']) and cash-max(coins.values())==D(case['no_asset'])
        assert total(ledger)[2]==D(8)+D(case['gross'])
        assert cash-max(v[1] for v in ledger)==D(case['no_best'])
        # Each sale affects the contribution of starts at exit-167h through exit inclusive.
        diffs=Counter()
        for closed,gain,_,_ in ledger:
            diffs[max(first,closed-T+ONE)]+=gain
            diffs[closed+ONE]-=gain
        by_start={}
        dt=first;net=D(0)
        while dt<=END-T:
            net+=diffs[dt]
            by_start[dt]=net
            dt+=ONE
        peak=max(by_start.values())
        best={d for d,gain in by_start.items() if gain==peak}
        starts[a].append(best)
        if a=='restart':assert START in best
        after=[sale for sale in ledger if not (START<=sale[0]<START+T)]
        if a=='restart':assert total(after)[0]==cash-peak
        output.append(dict(label='/'.join(case[k] for k in ('window','feed','hours','micro')),
                   count=len(ledger),keep=len(after),all_cash=total(ledger),without_common_week=total(after),
                   without_own_strongest_week=cash-peak,interval_count=len(by_start)))
    assert len(set(row['label'] for row in output))==24
    assert sum(len(a) for a in source.values())==sum(row['count'] for row in output)==1624
    assert overlap=={24:96,48:78,72:60}
    common={a:sorted(set.intersection(*all_sets)) for a,all_sets in starts.items()}
    assert len(common['restart'])==18 and not common['full']
    def summary(rows):
        scores={}
        for name in ('all_cash','without_common_week'):
            scores[name]=[]
            for values in zip(*(r[name] for r in rows)):
                scores[name].append(dict(above=sum(v>8 for v in values),low=min(values),high=max(values)))
        v=[r['without_own_strongest_week'] for r in rows]
        scores['own_week_removed']=dict(above=sum(x>8 for x in v),low=min(v),high=max(v))
        return scores
    return dict(study='PIP-447',control='Historical fixed sales only',forward_trades=0,
        charges=['recorded','commission and fixed fee refunded','gross before modeled costs'],
        shared_start_utc=START.isoformat()+'Z',coinciding_starts={k:len(v) for k,v in common.items()},
        inputs=pins,duplicate_restart_rows=dict(overlap),interval_count=sum(row['interval_count'] for row in output),
        summaries={a:summary([r for r in output if r['label'].startswith(a+'/')]) for a in ('full','restart')},results=output)
if __name__=='__main__':
    result=audit()
    path=H/'Joint.json'
    doc=(json.dumps(result,default=str,indent=2,sort_keys=True)+'\n').encode('utf8')
    if sys.argv[1:]==['write']:
        with path.open('xb') as file:file.write(doc)
    else:assert not sys.argv[1:]
    assert path.read_bytes()==doc
    print(json.dumps([result['interval_count'],result['summaries']],default=str))
