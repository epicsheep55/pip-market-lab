"""PIP-249 post-result challenge. Only the five-minute history rule changes."""
import csv
from datetime import UTC,datetime
from pathlib import Path
import json
import sys
from unittest.mock import patch
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
import ledger
import source
from source import require,digest,ROOT,Tape
from replay import pack,table


def consolidation(block):
    if len({slot//12 for slot in block}) != 24:
        return None
    low = min(bar[2] for bar in block.values())
    volume = sum(bar[3] for bar in block.values())
    return low*volume,block[max(block)][1]


def challenge():
    captured = {}
    original = source.attach_day
    def capture(t,d,block,slots):
        original(t,d,block,slots)
        if slots==288 and (v:=consolidation(block)) is not None:
            captured.setdefault(id(t),{})[d]=v
    with patch.object(source,'attach_day',capture):
        tapes,meta = source.read_all()
    require(pack(meta)==(ROOT/'Source.json').read_bytes(),'changed original inputs')
    signals = dict(tapes)
    overview = {}
    for n in ['BONK','ORCA','WIF']:
        t = tapes[n]
        require(t.counts['absent_intervals_in_files']==t.counts['truncated']==0,'full timestamps')
        c = captured[id(t)]
        require(all(c[d]==(v,t.close[d]) for d,v in t.turnover.items()), 'unchanged complete dates')
        proxy = {d:v[0] for d,v in c.items()}
        signals[n] = Tape(t.opening,{d:v[1] for d,v in c.items()},proxy)
        overview[n] = dict(original=len(t.turnover),revised=len(proxy),
                           strict_open=len(t.opening),strict_close=len(t.close))
        t.turnover = proxy
    original_schedule = ledger.schedule
    def revised_schedule(exec_tapes,period,omit=''):
        require(exec_tapes is tapes,'unrecognized prices')
        return original_schedule(signals,period,omit)
    with patch.object(ledger,'schedule',revised_schedule):
        data=ledger.run(tapes)
    with (ROOT/'Decisions.csv').open(encoding='ascii') as f:
        old=list(csv.DictReader(f))
    for period in ledger.PERIODS:
        pairs=[(x,y) for x,y in zip(old,data['Decisions'],strict=True) if x['period']==period]
        require(all(x['entry']==y['entry'] and x['period']==y['period'] for x,y in pairs),'dates')
        overview[period]=dict(weeks=len(pairs),availability_changes=sum(int(x['available'])!=y['available'] for x,y in pairs),
            changed_narrow=sum(x['narrow']!=y['narrow'] for x,y in pairs),
            changed_wide=sum(x['wide']!=y['wide'] for x,y in pairs),
            min_eligible=min(y['available'] for _,y in pairs),max_eligible=max(y['available'] for _,y in pairs))
    return data,overview


def main(action):
    require(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,'Python 3.12 -B')
    require(action in ('seal','run','check'),'mode')
    original = json.loads((ROOT/'Sealed.json').read_bytes())
    receipt = json.loads((ROOT/'Receipt.json').read_bytes())
    for name,pin in {**original['hashes'],**receipt['files'],'Sealed.json':receipt['seal']}.items():
        require(digest((ROOT/name).read_bytes())==pin,'original changed')
    pins = {p.name:digest(p.read_bytes()) for p in (HERE/'Plan.md',Path(__file__),ROOT/'Receipt.json')}
    toy = {i*12:(1,i,7,2) for i in range(24)}
    require(consolidation(toy)==(336,23),'one active last slot')
    del toy[12]
    require(consolidation(toy) is None,'hour without activity')
    seal = HERE/'Sealed.json'
    if action=='seal':
        with seal.open('xb') as f:
            f.write(pack(dict(utc=datetime.now(UTC).isoformat(),pins=pins)))
        return
    require(json.loads(seal.read_bytes())['pins']==pins,'supplement changed')
    data,counts=challenge()
    results={k+'.csv':table(v) for k,v in data.items()}
    results['Coverage.json']=pack(counts)
    results['Receipt.json']=pack(dict(files={k:digest(b) for k,b in results.items()},
                                rows={k:len(v) for k,v in data.items()},seal=digest(seal.read_bytes())))
    for name,b in results.items():
        p=HERE/name
        if action=='run' and not p.exists():
            with p.open('xb') as f:
                f.write(b)
        require(p.read_bytes()==b,'changed '+name)
    print(action,counts)


if __name__=='__main__':
    main(*sys.argv[1:])
