"""Prepare earlier nominations. Never read a simulated sale or a candidate's ending cash."""
import sys,gc,math
from pathlib import Path
DIR=Path(__file__).resolve().parent
sys.path[:0]=[str(DIR.parent),str(DIR.parent/'transfer'),str(DIR.parent/'preflight')]
import history,review
from common import *
from collections import defaultdict,Counter
WEEK='robustness/omit_jump'
PEER='robustness/peer_drop'
EARLY=(v.epoch('2024-07-08'),v.epoch('2025-07-25'))
LATER=v.WINDOWS['all']
PRIOR='4d5f4f733c8659f12fce53b3226401b55c76320b462f76aefaa44a3d219b1315'
def rows(p):return csv.DictReader(io.StringIO(read(p).decode('ascii')),strict=True)
def calendar(limits):return [v.iso(t)for t in range(*limits,6*v.H)]
def pins():
    history.verify()
    assert hashed(HERE/'transfer/Receipt.json')==PRIOR
    assert hashed(HERE/'transfer/Nominations.csv')==data(HERE/'transfer/Receipt.json')['files']['Nominations.csv']
    assert hashed(HERE/'Nominated.json')==review.choices.PIN
    assert hashed(HERE/'Nominations.csv')==data(HERE/'Nominated.json')['source']
    return {p.relative_to(HERE).as_posix():hashed(p)for p in (DIR/'Plan.md',DIR/'prepare_v2.py',
        HERE/'transfer/history.py',HERE/'transfer/Receipt.json',HERE/'Freeze.json',HERE/'Nominated.json',
        HERE/'preflight/review.py',HERE/'preflight/compare_picks.py')}
def prior():
    schedules=defaultdict(dict)
    for r in rows(HERE/'transfer/Nominations.csv'):
        if r['period']!='early' or r['rule'] not in ('original',WEEK):continue
        s=schedules[r['rule']]
        assert r['decision_utc'] not in s
        s[r['decision_utc']]=r['symbol']
    assert set(schedules)=={'original',WEEK} and all(list(d)==calendar(EARLY) for d in schedules.values())
    return schedules
def source(methods,book,limits):
    picks={n:{} for n in ['original',*methods]}
    for d in range(*limits,6*v.H):
        block={s:tuple(float(book[s][t].c) for t in range(d-168*v.H,d,v.H)) for s in v.TICKERS}
        assert len(block)==7 and all(len(a)==168 and all(0<x and math.isfinite(x)for x in a)for a in block.values())
        nom=v.rank({s:v.features(values)for s,values in block.items()})[0]
        stamp=v.iso(d)
        picks['original'][stamp]=nom or ''
        for k,m in methods.items():
            name=m(block.copy(),nom)
            assert name in (None,*v.TICKERS)
            assert k!=WEEK or name in (None,nom)
            picks[k][stamp]=name or ''
    return picks
def output(picks):
    return table([dict(rule=key,decision_utc=stamp,symbol=s)for key,a in picks.items()for stamp,s in a.items()])
def raw(file):
    schedules=defaultdict(dict)
    for r in rows(file):
        key,stamp,s=r.values()
        assert s in ('',*v.TICKERS) and stamp not in schedules[key]
        schedules[key][stamp]=s
    return dict(schedules)
def inputs(save):
    assert data(DIR/'Setup-v2.json')==pins()
    methods={k:load_rule(k,pin)for k,pin in freeze()['rules'].items()if k==WEEK or k.startswith('ideas/')}
    assert len(methods)==9
    late,_,_,archive=module['inputs']()
    known=raw(HERE/'Nominations.csv')
    assert len(known)==25 and all(list(seq)==calendar(LATER)for seq in known.values())
    reconstructed=source(methods,late,LATER)
    assert all(known[k]==seq for k,seq in reconstructed.items())
    del late
    gc.collect()
    tape,receipt=history.other()
    assert json.loads(pack(receipt))==data(HERE/'transfer/Receipt.json')['extra_archive']
    early=history.slice_market(tape,*EARLY,v)
    choices=source(methods,early,EARLY)
    assert all(choices[k]==seq for k,seq in prior().items())
    assert len(choices)==10 and all(len(s)==1528 for s in choices.values())
    pin=keep(DIR/'Earlier.csv',output(choices),save)
    evidence=dict(setup=hashed(DIR/'Setup-v2.json'),predictions=pin,alternative_decisions=8*1528,matched_old=2*1528,matched_late=10*2056,
                  prior=PRIOR,source=archive)
    print(pin,keep(DIR/'Inputs.json',pack(evidence),save))
if __name__=='__main__':
    cmd,=sys.argv[1:]
    if cmd=='seal':print(keep(DIR/'Setup-v2.json',pack(pins()),True))
    elif cmd in ('save','verify'):inputs(cmd=='save')
    else:raise SystemExit('seal, save, verify')
