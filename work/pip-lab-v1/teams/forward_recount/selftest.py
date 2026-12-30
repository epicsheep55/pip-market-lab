"""Held stages plus a virtual final comparison in memory. Never opens a real stage 3."""
import json
import sys
from collections import Counter
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import verify as v


def encode(d):
    return (json.dumps(d,sort_keys=True,separators=(',',':'))+'\n').encode('ascii')


def test():
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated
    assert sys.flags.no_site and sys.dont_write_bytecode and Path.cwd().resolve()==v.LAB
    stages,raw,study,universe,previous=v.held()
    prefix=v.aggregate(previous,stages)
    assert prefix['rows']==48 and prefix['selected_rows']==5 and prefix['cash_rows']==43
    assert prefix['distinct_selection_windows']==4 and prefix['selected_above_ceiling']==5
    assert prefix['at_or_below_principal']==prefix['at_or_below_ceiling']==0
    assert prefix['opening_minimums']=={'1000000':4,'5000000':24}
    assert prefix['standard_selected_rows']['missing']==5
    assert prefix['standard_cash_rows']['zero']==43
    # Replace only the future files. The public prefix and all frozen hashes stay real.
    f=v.FIELD
    mock={f/'3.json':None,f/'began-3.json':None,f/'comparison-6.json':None}
    oldread,oldfile,oldexists=Path.read_bytes,Path.is_file,Path.exists
    def read(path):
        if path in mock:
            if mock[path] is None:
                raise FileNotFoundError('virtual input missing')
            return mock[path]
        return oldread(path)
    def isfile(path):
        return mock[path] is not None if path in mock else oldfile(path)
    def exists(path):
        return mock[path] is not None if path in mock else oldexists(path)
    negatives=Counter()
    def reject(label,fn,*args):
        try:
            fn(*args)
        except (ValueError,IndexError,KeyError,TypeError,FileNotFoundError):
            negatives[label]+=1
        else:
            raise AssertionError('accepted '+label)

    # These synthetic bids are exactly 1.20, 0.80, 1.00 and 1.05 times their opening asks.
    now=v.WHEN['3'][0]+19
    clock=now*1000-430
    began=dict(stage='3',plan=study,at=now-2)
    last=dict(stage='3',plan=study,halt=False,receipt=now,done=now,notes={},
              attempts=[dict(at=now-1,end=now,status=200,method='ticker/24hr',digest='c'*64)],
              ticks={sym:[clock,'1.00','1.01','100','100'] for sym in universe})
    expected={
        'XRPUSDT':('0.93804',124000,114826,104178),
        'TAOUSDT':('144.08',-124000,-132183,-141348),
        'SOLUSDT':('59.30',0,-8678,-18585),
        'SOLUSDC':('62.223',31000,22198,12106)}
    perfect=deepcopy(previous)
    b=perfect['windows'][1]
    for symbol,(bid,gross,standard,stress) in expected.items():
        last['ticks'][symbol]=[clock,bid,bid,'500','500']
        record=b['prices'][symbol]
        record.update(price='priced',bid=bid,bid_ms=clock,duration_ms=clock-record['ask_ms'],
                      net={'spread':gross,'standard':standard,'stress':stress})
    for row in b['choices']:
        n=0 if row['chosen'] is None else expected[row['chosen']][2]
        row['net']=n
        row['vs_sol']=n-(-8678 if row['basket']=='majors' else 22198)
    def load(record,comparison):
        sample=deepcopy(comparison)
        mock[f/'3.json']=encode(record)
        mock[f/'began-3.json']=encode(began)
        sample['raw']['3']=v.digest(mock[f/'3.json'])
        mock[f/'comparison-6.json']=encode(sample)
        return v.digest(mock[f/'comparison-6.json'])
    with patch.object(Path,'read_bytes',read),patch.object(Path,'is_file',isfile),patch.object(Path,'exists',exists):
        final_digest=load(last,perfect)
        audit=v.final_check(final_digest)
        counts=audit['counts']
        assert counts['standard_selected_rows']==v.outcomes([None,None,114826,-132183,114826])
        assert counts['distinct_by_variant']['standard']==v.outcomes([None,None,114826,-132183])
        assert counts['cash_vs_sol']==v.outcomes([None]*22+[8678]*9+[-22198]*12)
        assert counts['selected_vs_sol']==v.outcomes([None]*2+[123504,-123505,123504])
        assert counts['baseline_by_variant']['stress']==v.outcomes([None,None,-18585,12106])
        reject('wrong final hash',v.final_check,'0'*64)
        mock[f/'3.json']+=b' '
        reject('wrong raw hash',v.final_check,final_digest)
        load(last,perfect)
        mock[f/'began-3.json']=encode(dict(began,at=now+2))
        reject('start order',v.final_check,final_digest)
        for key,value in [('receipt',now-5),('done',now+180),('stage','2'),('halt',True)]:
            reject('bad stage chronology or identity',v.final_check,load(dict(last,**{key:value}),perfect))
        for i,val in [(0,now*1000+1),(0,now*1000-90001),(1,'0.00000'),
                      (2,'0.05'),(3,'0.0000001'),(4,'0'),(1,0.123)]:
            corrupt=deepcopy(last)
            corrupt['ticks']['XRPUSDT'][i]=val
            reject('invalid quote or depth',v.final_check,load(corrupt,perfect))

        # Every decision, including cash, must reconcile individually.
        for i in range(2):
            for j in range(24):
                changed=deepcopy(perfect)
                r=changed['windows'][i]['choices'][j]
                r['net']=0 if r['net'] is None else r['net']+1
                reject('changed decision net',v.final_check,load(last,changed))
        for field in ['ask','bid','ask_ms','bid_ms','duration_ms','minimum','capacity','price']:
            changed=deepcopy(perfect)
            changed['windows'][1]['prices']['TAOUSDT'][field]=None
            reject('changed trade fact',v.final_check,load(last,changed))
        for s in expected:
            for variant in ('standard','stress','spread'):
                changed=deepcopy(perfect)
                changed['windows'][1]['prices'][s]['net'][variant]+=1
                reject('changed variant',v.final_check,load(last,changed))
        for idx in (0,8,9,10,12):
            changed=deepcopy(perfect)
            changed['windows'][1]['choices'][idx]['vs_sol']+=1
            reject('changed SOL offset',v.final_check,load(last,changed))
        for field,value in [('orders',False),('closed_for_promotion',1),
                            ('eligible_pilot_count',1),('distinct_selection_windows',5)]:
            reject('false capacity or type',v.final_check,load(last,dict(perfect,**{field:value})))
        changed=deepcopy(perfect)
        changed['raw']['2']='0'*64
        reject('rewritten missing stage',v.final_check,load(last,changed))
        changed=deepcopy(perfect)
        changed['windows'][0]['prices']['BTCUSDT']['price']='priced'
        reject('invented sale',v.final_check,load(last,changed))

        partial=deepcopy(last)
        partial['ticks']['XRPUSDT'][3]='0.790'
        partial_report=deepcopy(perfect)
        partial_report['windows'][1]['prices']['XRPUSDT'].update(
            price='exit depth',net=dict(spread=None,standard=None,stress=104178))
        for i in (8,10):
            partial_report['windows'][1]['choices'][i].update(net=None,vs_sol=None)
        partial_counts=v.final_check(load(partial,partial_report))['counts']
        assert partial_counts['standard_selected_rows']['missing']==4
        assert partial_counts['distinct_by_variant']['stress']['priced']==2
        missing=deepcopy(last)
        for s in ('SOLUSDT','TAOUSDT'):
            del missing['ticks'][s]
        reject('silent tick loss',v.final_check,load(missing,perfect))
        missing_report=deepcopy(perfect)
        for s in ('SOLUSDT','TAOUSDT'):
            missing['notes'][s]='stale or invalid'
            p=missing_report['windows'][1]['prices'][s]
            for k in ('bid','bid_ms','duration_ms'):
                del p[k]
            p.update(price='exit missing',net={})
        for r in missing_report['windows'][1]['choices'][:12]:
            r['vs_sol']=None
            if r['chosen']=='TAOUSDT':
                r['net']=None
        lost=v.final_check(load(missing,missing_report))['counts']
        assert lost['selected_vs_sol']['missing']==5 and lost['cash_vs_sol']['priced']==12
        assert lost['standard_selected_rows']['missing']==3
        reject('invented missing closure',v.final_check,load(missing,perfect))
        strict_last=deepcopy(last)
        strict_last['ticks']['XRPUSDT'][0]=now*1000-90000
        assert v.tick(strict_last,'XRPUSDT')[0]==now*1000-90000
    assert v.settle(Fraction(1),Fraction(1),Fraction(1),Fraction(1))==dict(
        spread=0,standard=-8678,stress=-18585)
    assert v.capacity('0.62')=='at or below principal' and v.capacity('0.620001')=='above principal'
    assert v.capacity('0.8')=='above principal' and v.capacity('0.800001')=='above ceiling'
    reject('duplicate keys',v.decode,b'{"net":1,"net":0}')
    return dict(scope='held stages 1–5 and synthetic tests only',
                prefix_sha256=v.PREFIX,verifier_sha256=v.digest((HERE/'verify.py').read_bytes()),
                test_sha256=v.digest(Path(__file__).read_bytes()),rejected_edits=dict(negatives),
                rejected_total=sum(negatives.values()),held_counts=prefix,
                synthetic_cases=['all three variants with repeated selection','selective depth failure',
                                 'missing token and missing SOL','exact age and minimum boundaries'])


if __name__=='__main__':
    output=test()
    data=(json.dumps(output,indent=2,sort_keys=True)+'\n').encode('utf8')
    path=HERE/'Precheck.json'
    if path.exists():
        assert path.read_bytes()==data
    else:
        with path.open('xb') as f:
            f.write(data)
    print('Prefix verified. Rejected edits',output['rejected_total'],'Precheck SHA-256',v.digest(data))
