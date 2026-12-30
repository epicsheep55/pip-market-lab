"""PIP-464. Read-only regression test using only the frozen engine and synthetic markets."""
from datetime import datetime, UTC
from decimal import Decimal as D, localcontext
from hashlib import sha256
from itertools import product
from pathlib import Path
import json
import runpy
import sys

HOME = Path(__file__).resolve().parent
ENGINE = HOME.parents[2]/'relay128/ideas/retest/primary.py'
PIN = '6558f6aaa125f8687b1e0f1004196800539ec3b18b3649280e2887bae44a95b8'
FAKE = ('amber','violet')
COIN = 'LAB_UNIT'
H = 3600
T = int(datetime(2000,1,1,tzinfo=UTC).timestamp())
END = T+288*H
STARTS = {'full':T-6*H,'restart':T}
CONTROLS = {'amber':(D('8.1'),D('8.2')),'violet':(D('8.3'),D('8.4'))}
RULE = dict(minimum='1',maximum='10',step='1',tick='.0001',
            quote_min='.1',quote_max='10',min_funds='.1')
CAP = D('.62')


def fixture(engine):
    signals = {feed:{t:('',0) for t in range(T-6*H,END,6*H)} for feed in FAKE}
    signals['amber'][T] = (COIN,24)
    signals['violet'][T] = (COIN,72)
    signals['amber'][T+96*H] = ('LAB_LEFT',24)
    signals['violet'][T+192*H] = ('LAB_RIGHT',72)
    rules = {s:RULE.copy() for s in (COIN,'LAB_LEFT','LAB_RIGHT')}
    # Expand both signal calendars on both execution books, before any account decisions.
    union = {(e,s):set() for e in FAKE for s in rules}
    for calendar in signals.values():
        for d,(s,length) in calendar.items():
            if not s:
                continue
            assert d+(length+1)*H < END
            for e in FAKE:
                union[e,s].add(d-H)
                union[e,s].update(d+j*H for j in range(1,length+2))
    diagonal = engine['coverage'](signals,END)
    assert {k:len(v) for k,v in union.items()} == {
        (e,c):size for e in FAKE for c,size in ((COIN,74),('LAB_LEFT',26),('LAB_RIGHT',74))}
    assert all(diagonal[k]<=union[k] for k in diagonal)
    assert sum(map(len,union.values()))==348 and sum(map(len,diagonal.values()))==200
    records = []
    for (e,s),hours in sorted(union.items()):
        for t in sorted(hours):
            mark = '.4990' if e=='amber' else '.5190'
            if s==COIN:
                if t==T+25*H:
                    mark = '.5500' if e=='amber' else '.5700'
                if t==T+73*H:
                    mark = '.6000' if e=='amber' else '.5800'
            records.append(dict(feed=e,symbol=s,hour=engine['stamp'](t),open=mark,low=mark,close=mark))
    return signals, rules, union, records


def run(engine):
    signals, rules, grid, records = fixture(engine)
    def desk(rows=records):
        return engine['Prices'](engine['market'](rows,grid),rules)
    def ledger(cache,signal,execution,m=0,window='full'):
        return engine['account'](STARTS[window],END,(window,execution,m),
                                 signals[signal],CONTROLS[execution],cache)
    cases = list(product(STARTS,FAKE,FAKE,(0,200)))
    def ordered(inputs):
        cache = desk()
        results = {}
        for w,f,e,m in inputs:
            a,s,r,issue = ledger(cache,f,e,m,w)
            assert not issue and len(s)==2 and a['sales']==2 and not a['missing']
            assert (a['control'],a['passive'])==CONTROLS[e] and a['feed']==e
            assert (s[0]['symbol'],s[1]['symbol'])==(COIN,'LAB_LEFT' if f=='amber' else 'LAB_RIGHT')
            assert all(row['feed']==e and row['window']==w for row in s+r)
            assert s[0]['entry']==engine['stamp'](T+H)
            assert s[0]['exit']==engine['stamp'](T+(25 if f=='amber' else 73)*H)
            assert s[0]['buy']==D('.4995' if e=='amber' else '.5196')
            assert s[0]['units']==1
            assert s[0]['debit']==s[0]['buy']*D('1.001')+D(m)/1000000
            assert a['cash']==D(8)+sum(row['credit']-row['debit'] for row in s)
            assert [v['status'] for v in r].count('bought')==2
            results[w,f,e,m] = (a,s,[(v['decision'],v['symbol'],v['status']) for v in r])
        assert len(cache.log)==32 and len(cache.new)==len(cache.cache)==16
        assert sum(r['repeated'] for r in cache.log)==16
        return results
    forward = ordered(cases)
    assert forward==ordered(reversed(cases))

    def get(cache,args):
        e,m,cap,length = args
        info = dict(window='full',feed=e,micro=m,symbol=COIN,decision=engine['stamp'](T))
        status,sale,used = cache.lookup(info,T,cap,length)
        return (status,tuple(str(sale[k]) for k in ('exit','debit','credit')) if sale else ()),used
    base = ('amber',0,CAP,24)
    changes = {'execution':('violet',0,CAP,24),'micro':('amber',200,CAP,24),
               'cap':('amber',0,D('.48'),24),'planned_hours':('amber',0,CAP,72)}
    witnesses = {}
    for col,(field,alternate) in enumerate(changes.items()):
        # Dropping exactly this component would collide and replay the wrong response.
        assert base[:col]+base[col+1:]==alternate[:col]+alternate[col+1:]
        expected = {args:get(desk(),args)[0] for args in (base,alternate)}
        assert expected[base]!=expected[alternate]
        for sequence in ((base,alternate),(alternate,base)):
            cache = desk()
            for args in sequence:
                assert get(cache,args)==(expected[args],'computed')
            for args in reversed(sequence):
                assert get(cache,args)==(expected[args],'shared_day')
            assert len(cache.cache)==2
        witnesses[field] = expected[alternate]
    assert witnesses['cap'][0]=='close'
    assert get(desk(),('amber',0,D('.50'),24))[0][0]=='ok'
    assert get(desk(),('amber',200,D('.50'),24))[0][0]=='close'

    def alter(rows,e,offset,edit):
        modified=[]
        matches=0
        for row in rows:
            r=row.copy()
            if (r['feed'],r['symbol'],r['hour'])==(e,COIN,engine['stamp'](T+offset*H)):
                matches+=1
                edit(r)
            modified.append(r)
        assert matches==1
        return modified

    def status(result):
        return next(row['status'] for row in result[2] if row['decision']==engine['stamp'](T))
    gates = []
    for denied in FAKE:
        # The execution prior close alone becomes too expensive. Do not change its opening.
        bars = alter(records,denied,-1,lambda row:row.update(close='.70'))
        cache = desk(bars)
        for f,e in product(FAKE,FAKE):
            result=ledger(cache,f,e)
            assert status(result)==('close' if e==denied else 'bought')
            if f!=e:
                wrong=desk(bars)
                wrong.book[e,COIN][T-H]['close']=wrong.book[f,COIN][T-H]['close']
                hybrid=status(ledger(wrong,f,e))
                assert hybrid!=status(result)
                gates.append([denied,f,e,status(result),hybrid])

    # Missing evidence must fail preflight. Also remove it after preflight to test
    # the runtime error path without relaxing a single historical input check.
    incomplete=alter(records,'amber',30,lambda row:row.pop('close'))
    try:
        desk(incomplete)
    except engine['Unpriced']:
        pass
    else:
        raise AssertionError('incomplete input passed coverage')
    cache=desk()
    del cache.book['amber',COIN][T+30*H]['close']
    assert status(ledger(cache,'amber','amber'))=='bought'
    assert status(ledger(cache,'violet','violet'))=='bought'
    expected_debit=D('.4999995')
    for w in STARTS:
        result=ledger(cache,'violet','amber',0,w)
        a,s,r,issue=result
        assert status(result)=='unresolved' and not s and a['cash']==''
        assert a['missing']==a['unresolved']==1
        assert a['outstanding_debit']==issue['debit']==expected_debit
        assert a['remaining_cash']==D(8)-expected_debit
        assert 'missing close' in issue['cause']
    assert cache.log[-1]['repeated']==1
    return dict(task='PIP-464',scope='Synthetic PIP-440 engine contract only. No historical quote or account replay.',
                engine=PIN,program=sha256(Path(__file__).read_bytes()).hexdigest(),
                union_hours=348,diagonal_hours=200,account_cases=len(cases),both_orders_match=True,
                per_order=dict(lookups=32,distinct=16,reused=16),
                cache_fields=['status',['exit','debit','credit']],baseline=get(desk(),base)[0],
                omitted_dimension_witnesses=witnesses,
                gate_fields=['denied_prior','signal','execution','expected','wrong_gate'],
                gate_tests=gates,
                missing=dict(hour=30,field='close',execution='amber',signal='violet',hold=72,
                             preflight='rejected',after_debit='unresolved',cash='withheld',
                             outstanding=str(expected_debit),repeat='withheld'),
                limit='The adapter must retain both feed labels. An execution-only engine row cannot identify the originating signal.')


def render():
    assert sha256(ENGINE.read_bytes()).hexdigest()==PIN
    with localcontext():
        result=run(runpy.run_path(str(ENGINE)))
    return (json.dumps(result,indent=2)+'\n').encode('ascii')


if __name__=='__main__':
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode
            and sys.flags.isolated and sys.flags.no_site):
        raise SystemExit('Requires Python 3.12 -B -I -S')
    proof=render()
    assert (HOME/'Challenge.json').read_bytes()==proof
    print('PIP-464 synthetic regression verified',sha256(proof).hexdigest())
