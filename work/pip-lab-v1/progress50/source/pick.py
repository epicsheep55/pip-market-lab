"""Use the existing calendar and 3 prepared inputs. Compute only the eight missing nominations."""
import sys
from pathlib import Path
X=Path(__file__).resolve().parent
sys.path.insert(0,str(X.parent/'continuation'))
from day import *
L=v.epoch('2025-08-01')
R=v.epoch('2026-08-01')
U=v.epoch('2026-12-01')
TIMES={'full':L,'restart':R}
SOURCES2={'kucoin':'shared_a','binance':'shared_b'}
def seal():
    assert data(HERE2/'Inputs.json')['frozen']==frozen()
    tr=HERE/'transfer'
    assert hashed(tr/'Receipt.json')=='4d5f4f733c8659f12fce53b3226401b55c76320b462f76aefaa44a3d219b1315'
    for k,h in data(tr/'Receipt.json')['files'].items():assert hashed(tr/k)==h
    assert source_pins()
    return dict(choices=hashed(DIR/'Choices.json'),archive=hashed(tr/'Receipt.json'),study=hashed(X/'Plan.md'),
       program=hashed(X/'pick.py'),rules={k:x for k,x in freeze()['rules'].items()if k.startswith('ideas/')})
def alternative():
    base,proof=history.other()
    assert json.loads(pack(proof))==data(HERE/'transfer/Receipt.json')['extra_archive']
    return history.slice_market(base,L,U,v)
def measures(records):
    left={(r['decision'],r['kucoin'])for r in records if r['kucoin']}
    right={(r['decision'],r['binance'])for r in records if r['binance']}
    groups=Counter()
    for row in records:
        a,b=row['kucoin'],row['binance']
        tag='both_blank'if not(a or b)else'same'if a==b else'conflict'if a and b else'only_kucoin'if a else'only_binance'
        groups[tag]+=1
    assert len(left&right)==groups['same']
    return dict(kucoin=len(left),binance=len(right),union=len(left|right),shared=len(left&right),
      dates=len(records),events=dict(groups))
def nominations_b(save,pin):
    snap=seal()
    assert hashed(X/'Inputs.json')==pin and data(X/'Inputs.json')==snap
    old=defaultdict(dict)
    for r in rows(HERE/'transfer/Nominations.csv'):
        if r['period']not in SOURCES2.values()or r['rule']not in ('original',WEEK):continue
        t=v.epoch(r['decision_utc'])
        dest=old[r['period'],t]
        assert r['rule']not in dest
        dest[r['rule']]=r['symbol']
    assert len(old)==3896
    existing=nominations()
    kco=raw(HERE/'Nominations.csv')
    bx=alternative()
    methods={k:load_rule(k,pin)for k,pin in sorted(snap['rules'].items())}
    assert len(methods)==8
    upcoming=[]
    selection=[]
    for d in range(L,U,6*v.H):
        t=v.iso(d)
        for k in ('original',WEEK):assert old['shared_a',d][k]==kco[k][t]
        nom=old['shared_b',d]['original']or None
        first=old['shared_b',d][WEEK]
        assert first in ('',nom)
        prior={s:tuple(float(bx[s][h].c)for h in range(d-168*v.H,d,v.H))for s in v.TICKERS}
        assert len(prior)==7 and all(len(seq)==168 and all(math.isfinite(f)and f>0 for f in seq)for seq in prior.values())
        picks={k:fn(prior.copy(),nom)or ''for k,fn in methods.items()}
        assert all(s in ('',*v.TICKERS)for s in picks.values())
        decided=select(first,list(picks.values()))[1]
        upcoming.append(dict(decision=t,weekly=first,**picks))
        selection.append(dict(decision=t,kucoin=existing['later',d],binance=decided))
    assert len(selection)==1948
    report={name:measures([r for r in selection if v.epoch(r['decision'])>=s])for name,s in TIMES.items()}
    assert report['restart']['dates']==488
    files={f:keep(X/f,table(vals),save)for f,vals in [('Options.csv',upcoming),('Picks.csv',selection)]}
    result=dict(inputs=pin,files=files,overlap=report,computed=1948*8)
    print(keep(X/'Choices.json',pack(result),save),report)
if __name__=='__main__':
    op,*more=sys.argv[1:]
    if op=='seal':print(keep(X/'Inputs.json',pack(seal()),True))
    elif op in ('save','verify'):nominations_b(op=='save',*more)
    else:raise SystemExit('seal, save or verify')
