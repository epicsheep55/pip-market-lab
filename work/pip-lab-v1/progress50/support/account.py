"""Use new precommitted schedules only, reading the already-reconciled controls without rerunning them."""
from pathlib import Path
import sys
DROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(DROOT))
from decide import *
from score import account,summary,FEES
CALC=HERE/'evidence/round7/calculator'
COLS='decision symbol entry exit reason units buy sell debit credit net settled gross'.split()
METRICS='sales cash no_best no_asset drawdown positive stops total_net gross cost best asset_gain assets sale_months positive_months negative_months missing unresolved passive'.split()
def safe():
    assert data(DIR/'Choice-method.json')==source_pins()
    assert hashed(DIR/'Choices.json')=='7bdaf5692e663f6916ecd00ddd54e6e339e4dc4dec0a7c1f9578b4bd63147098'
    proof=data(DIR/'Choices.json')
    assert hashed(DIR/'Choices.csv')==proof['lists']
    assert all(s['nearest']['status']=='distinct' for s in proof['screen'].values())
    assert hashed(CALC/'Choices.csv')=='2bbc9608099430656d5bf3ea01899ed7f33a27c0678bce7e9e42f0d52b4a4200'
    assert list(rows(CALC/'Choices.csv'))==list(rows(DIR/'Choices.csv'))
    sample=HERE/'ideas/round7/Sample.csv'
    assert hashed(sample)=='12481eeacefe001726e5017255941794ce081e5cca773a1f6d0df3c47787cbb5'
    chosen=raw(sample)
    all_names=raw(DIR/'Earlier.csv')
    assert set(chosen)=={k for k in all_names if k.startswith('ideas/')}
    for k,seq in chosen.items():
        assert sorted(seq)==calendar(EARLY)[::100]
        assert all(all_names[k][d]==s for d,s in seq.items())
    assert hashed(HERE/'affordable/Agreement.json')=='cd066df113e49e0ca83a446bb04c6f1569ded1e688869cc6cafcaa34f01a44b1'
    rec=HERE/'affordable/Receipt.json'
    assert hashed(rec)==data(HERE/'affordable/Agreement.json')['receipt']
    for k,h in data(rec)['files'].items():assert hashed(rec.parent/k)==h
    return {p.relative_to(HERE).as_posix():hashed(p) for p in
       (DIR/'Choices.json',CALC/'Choices.csv',sample,rec,DIR/'account.py')}
def schedule():
    schedules=defaultdict(list)
    tagged=defaultdict(set)
    for a in rows(DIR/'Choices.csv'):
        p=a['period']
        for k in KEYS:schedules[p,k].append(a[k])
        if a['confirmed']:tagged[p].add((a['decision_utc'],a['confirmed']))
    for k in KEYS:
        schedules['recent',k]=schedules['later',k][-len(calendar(PERIODS['recent'])):]
    tagged['recent']=tagged['later']
    assert len(schedules)==9
    return schedules,tagged
def old():
    amounts={}
    ledger=defaultdict(list)
    for r in rows(HERE/'affordable/Accounts.csv'):
        if r['strategy']=='usual':
            amounts[r['period'],int(r['micro'])]={k:D(r[k]) for k in METRICS}
    for r in rows(HERE/'affordable/Sales.csv'):
        if r['strategy']=='usual':
            ledger[r['period'],int(r['micro'])].append(tuple(r[k] if i<5 else D(r[k])for i,k in enumerate(COLS)))
    assert len(amounts)==len(ledger)==12
    return amounts,ledger
def diagnostics(p,m,baseline,subset,confirmed):
    base={(t[0],t[1]):t for t in baseline}
    approved={k:y for k,y in base.items()if k in subset}
    rejected=base.keys()-approved.keys()
    new={(t[0],t[1]):t for t in confirmed}
    assert len(base)==len(baseline) and len(new)==len(confirmed) and set(new)<=subset and not rejected & set(new)
    shared=approved.keys() & new.keys()
    foregone=approved.keys()-new.keys()
    extra=new.keys()-base.keys()
    net=lambda b,a:sum((b[k][10] for k in a),D(0))
    delta=net(new,new)-net(base,base)
    shared_change=net(new,shared)-net(base,shared)
    assert delta==net(new,extra)-net(base,foregone)-net(base,rejected)+shared_change
    return dict(period=p,micro=m,usual=len(base),supported=len(approved),supported_net=net(base,approved),
              unsupported=len(rejected),unsupported_net=net(base,rejected),same=len(shared),change_shared=shared_change,
              displaced=len(foregone),displaced_net=net(base,foregone),added=len(extra),added_net=net(new,extra),delta=delta)
def run(save):
    assert safe()==data(DIR/'Account-method.json')
    controls,ledgers=old()
    schedules,tagged=schedule()
    book,rules,_,_=module['inputs']()
    tape,meta=history.other()
    assert json.loads(pack(meta))==data(HERE/'transfer/Receipt.json')['extra_archive']
    small=history.slice_market(tape,*EARLY,v)
    del tape
    out,tx,attribution=[],[],[]
    tests={}
    for period,(a,b) in PERIODS.items():
        market=small if period=='early'else book
        times=range(a,b,6*v.H)
        for micro in FEES:
            control=controls[period,micro]
            passive=control['passive']
            for k in KEYS:
                group=dict(period=period,strategy=k,micro=micro)
                if k=='weekly':
                    trades=ledgers[period,micro]
                    record=control.copy()
                    assert all(summary(trades,Counter())[field]==v0 for field,v0 in control.items() if field!='passive')
                else:
                    sequence=list(zip(times,schedules[period,k],strict=True))
                    trades,skip=account(sequence,market,rules,D(micro)/10**6,a,b)
                    vals=summary(trades,skip)
                    vals.update(passive=passive)
                    record={field:vals[field] for field in METRICS}
                    if k=='confirmed':
                        attribution.append(diagnostics(period,micro,ledgers[period,micro],tagged[period],trades))
                checks=dict(priced=not(record['missing']or record['unresolved']),ahead=record['cash']>max(8,passive))
                if period!='recent':
                    checks.update(trades=record['sales']>=100,weekly=record['cash']>control['cash'],without_sale=record['no_best']>8,
                                  without_coin=record['no_asset']>8)
                tests[f'{period}|{k}|{micro}']=checks
                out.append(dict(**group,**record,usual=control['cash'],delta=record['cash']-control['cash'],
                       qualifies=int(all(checks.values()))if k!='weekly'else 'control'))
                for t in trades:tx.append(dict(**group,**dict(zip(COLS,t,strict=True))))
    assert len(out)==len(tests)==36 and len(attribution)==12
    passed=[k for k in KEYS[1:] if all(all(tests[f'{p}|{k}|{x}'].values()) for x in(0,200)for p in PERIODS)]
    record=dict(files={fn:keep(DIR/fn,table(data0),save)for fn,data0 in
        (('Accounts.csv',out),('Sales.csv',tx),('Attribution.csv',attribution))},control_cases_reused=12,
        seal=hashed(DIR/'Account-method.json'),sample=128,decisions=3*(1528+2056),passed=passed,checks=tests)
    print(keep(DIR/'Receipt.json',pack(record),save),len(tx),'rows',passed)
    for r in out:
        if r['micro']in (0,200):
            print(r['period'],r['strategy'],r['micro'],r['sales'],*(round(r[k],5) for k in('cash','no_best','no_asset','delta')))
if __name__=='__main__':
    cmd,=sys.argv[1:]
    if cmd=='seal':print(keep(DIR/'Account-method.json',pack(safe()),True))
    elif cmd in ('save','verify'):run(cmd=='save')
    else:raise SystemExit('seal, save, verify')
