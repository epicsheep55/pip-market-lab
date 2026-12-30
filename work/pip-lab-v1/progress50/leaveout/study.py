"""Remove each market before ranking. No nominal retrospective substitutes."""
from pathlib import Path
import gc,sys
D0=Path(__file__).resolve().parent
sys.path[:0]=[str(D0.parent),str(D0.parent/'transfer')]
import history
from score import *
TEAM=HERE/'robustness/round3'
PROTO='b05d382d7776088406533deca1f6173856a38b8e2dbf01903541d5feebe47e7f'
IMPL='1f8648f8db052aaa8fbaccca0bba9684a761ee620c81e26ef97dbdf878a68184'
LONG=SPANS['all']
EARLY=(v.epoch('2024-07-08'),v.epoch('2025-07-25'))
filters=('original','robustness/omit_jump','costs/impulse')
def validate():
    history.verify()
    assert hashed(TEAM/'Protocol.md')==PROTO and hashed(TEAM/'nominations.py')==IMPL
    return {p.relative_to(LAB).as_posix():hashed(p)for p in (D0/'study.py',TEAM/'Protocol.md',TEAM/'nominations.py',HERE/'Freeze.json',
          HERE/'transfer/history.py',HERE/'transfer/Agreement.json',HERE/'transfer/Accounts.csv',HERE/'Accounts.csv',HERE/'Agreement.json')}
def make(book,left,right,fn,select):
    picked={(name,f):[]for name in v.TICKERS for f in filters}
    for d in range(left,right,6*H):
        features=v.history(book,d)
        assert features and len(features)==7
        closed={s:tuple(float(book[s][p].c)for p in range(d-168*H,d,H)) for s in v.TICKERS}
        for omitted in v.TICKERS:
            selected=select(features,omitted)
            assert selected==v.rank(features,omitted)[0] and selected!=omitted
            for f in filters:
                result=selected if f=='original'else fn[f](closed.copy(),selected)
                assert result in (selected,None)
                picked[omitted,f].append((d,result or ''))
    return picked
def baseline():
    found={}
    for short,fld,tag,file in (('full','span','all',HERE/'Accounts.csv'),('early','period','early',HERE/'transfer'/'Accounts.csv')):
        for r in csv.DictReader(io.StringIO(read(file).decode())):
            if r[fld]==tag and r['rule']in filters and int(r['micro'])in(0,200):
                found[short,r['rule'],int(r['micro'])]=r
    assert len(found)==12
    return found
def evaluate(mode):
    assert mode in ('save','verify')
    save=mode=='save'
    pins=validate()
    assert pins==data(D0/'Sealed.json')
    select=runpy.run_path(str(TEAM/'nominations.py'))['rank_without']
    fixed=freeze()
    strategies={f:load_rule(f,fixed['rules'][f]) for f in filters if f!='original'}
    reference=baseline()
    market,rules,_,_=module['inputs']()
    allrows=[]
    predictions={}
    picks={}
    for period,(left,right) in (('full',LONG),('early',EARLY)):
        if period=='early':
            del market
            gc.collect()
            tape,info=history.other()
            market=history.slice_market(tape,left,right,v)
            del tape
            gc.collect()
        nominated=make(market,left,right,strategies,select)
        for (omitted,name),seq in nominated.items():
            assert len(seq)==(2056 if period=='full'else 1528)
            key=period+'|'+omitted+'|'+name
            predictions[key]=sha(','.join(n for _,n in seq).encode('ascii'))
            picks[key]=sum(1 for d,n in seq if n)
            for micro in (0,200):
                trades,miss=account(seq,market,rules,D(micro)/1000000,left,right)
                assert not any(t[1]==omitted for t in trades)
                fields=summary(trades,miss)
                ref=reference[period,name,micro]
                hold=D(ref['passive'])
                records=dict(period=period,omitted=omitted,rule=name,micro=micro,**fields,
                    passive=hold,original_cash=D(ref['cash']),delta=fields['cash']-D(ref['cash']),
                    profitable=int(fields['cash']>START),above_both=int(fields['cash']>max(8,hold)),
                    meets_full_checks=int(fields['sales']>=100 and fields['cash']>max(START,hold)
                       and fields['no_asset']>8 and fields['no_best']>8 and not fields['unresolved'] and not fields['missing']))
                allrows.append(records)
    rows=keep(D0/'Accounts.csv',table(allrows),save)
    receipt=dict(seal=hashed(D0/'Sealed.json'),accounts=rows,assignments=predictions,nonempty=picks,count=len(allrows))
    assert len(allrows)==84 and len(picks)==42
    print(keep(D0/'Receipt.json',pack(receipt),save))
    for p in ('full','early'):
        for name in filters:
            for micro in (0,200):
                r=[x for x in allrows if x['period']==p and x['rule']==name and x['micro']==micro]
                print(p,name,micro,sum(x['profitable']for x in r),sum(x['above_both']for x in r),sum(x['meets_full_checks']for x in r),
                     ' '.join(x['omitted']+' '+format(x['cash'],'.3f')for x in r if micro==0 or x['omitted']=='ZEC'))
if __name__=='__main__':
    cmd,=sys.argv[1:]
    if cmd=='seal':print(keep(D0/'Sealed.json',pack(validate()),True))
    else:evaluate(cmd)
