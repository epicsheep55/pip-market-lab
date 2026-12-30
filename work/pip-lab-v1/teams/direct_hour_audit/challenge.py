"""Synthetic-only PIP-80 proof. The tested module exports no network or file readers."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
STUDY=HERE.parents[1]/'direct_hour'
sys.path[:0]=[str(HERE),str(STUDY)]
import audit as a
import prices as p

T=1_900_000_000_000
PIN='f4e53d7391478a585b492f7207e815f9dd0534d10fc8286a7272c7b89c4eaf53'


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def reject(call):
    try:
        call()
    except ValueError:
        return
    raise AssertionError('expected a refusal')


def quote(at,qty,minimum,path='direct'):
    expected=(400*minimum+396)//397
    return dict(status='ok',sent=at-150,got=at,server=at-at%1000,
                path=path,expected=expected,minimum=minimum,in_qty=qty)


def trio(path='direct',now=626129,later=626130,start=T):
    return [quote(start,620000,45003,path),quote(start+2000,45003,now,path),
            quote(start+3600000,45003,later,path)]


def money():
    methods={}
    total=0
    for case,n in product(a.CASES,range(3)):
        e=a.thresholds(case,n)
        methods[f'{case}_{n}']=e
        p0=e['threshold']
        f0=e['floor95']
        h0=e['opening85']
        values={1,620000,2**64-1}
        for center in (p0,f0,h0):
            if center is not None:
                values.update((center-1,center,center+1))
        for here,there in product(sorted(values),repeat=2):
            opponent=p.bounds(here,there,case,n)
            model=a.bounds(here,there,case,n)
            a.equal(model,opponent)
            assert (model['initial']>0)==(here>=p0)
            assert (model['later']>0)==(there>=p0)
            assert model['difference']==model['later']-model['initial']
            assert model['floor95']==(here>=f0)
            assert model['opening85']==(h0 is not None and here>=h0)
            assert model['cap80'] and model['cap82']
            total+=1
        assert (h0 is None)==(n==2)
    assert a.bounds(626129,626129,'reference',0)['later']==0
    assert a.bounds(626130,626130,'reference',0)['initial']==100000
    assert a.bounds(595129,1,'reference',0)['floor95']
    assert not a.bounds(595128,1,'reference',0)['floor95']
    assert a.bounds(1,2,'stress',1)['difference']==99500
    assert a.bounds(1,2,'reference',1)['difference']==100000
    invalid=[(0,1,'high',0),(1,-1,'low',0),(2**64,1,'low',1),(1,2**64,'low',1),
             (True,1,'reference',2),(1,True,'stress',0),(1.0,3,'low',1),
             (1,2,'bad',1),(1,2,'low',3),(1,2,'low',True),(1,2,'low',-1)]
    for args in invalid:
        for fn in (p.bounds,a.bounds):
            reject(lambda:fn(*args))
    return dict(thresholds=methods,paired_checks=total,invalid_inputs=len(invalid))


def routing():
    outcomes=Counter()
    def compare(rows,code):
        assert a.measure(*rows)==p.measure(*rows)==code
        outcomes[code]+=1
    for path in ('direct','bridge'):
        compare(trio(path),path)
        for idx,steps in [(1,(-1,0,1,19999,20000,20001)),
                          (2,(3509999,3510000,3510001,3689999,3690000,3690001))]:
            phase='later' if idx==2 else 'immediate'
            for i,diff in enumerate(steps):
                row=trio(path)
                row[idx]=quote(T+diff,row[0]['minimum'],600000,path)
                compare(row,phase+'_clock' if i in (0,5) else path)
            for amount in (45002,45004,trio(path)[0]['expected']):
                row=trio(path)
                row[idx]['in_qty']=amount
                compare(row,phase+'_wrong_amount')
            row=trio(path)
            row[idx].update(path='bridge' if path=='direct' else 'direct',in_qty=1)
            compare(row,phase+'_route_change')
    for i,label in [(0,'buy'),(1,'immediate'),(2,'later')]:
        rows=trio()
        rows[i]=None
        compare(rows,('start' if i==0 else label)+'_missing')
        for status in p.FAILURES:
            rows=trio()
            old=rows[i]
            rows[i]=dict(status=status)
            if status not in ('unpriced','stopped','overrun'):
                rows[i].update(in_qty=old['in_qty'],sent=old['sent'],got=old['got'])
            compare(rows,label+'_'+status)
    wrong=trio()
    wrong[0]['in_qty']+=1
    compare(wrong,'immediate_wrong_amount')
    wrong[1]=None
    compare(wrong,'immediate_missing')
    # Reversed server clocks cannot change a passing receipt interval.
    rows=trio()
    rows[1]=quote(T,45003,630000)
    rows[0]['server']=T+1000
    rows[1]['server']=T-5000
    compare(rows,'direct')
    # Identical server intervals would suggest eligibility when the receipt misses it.
    rows=trio()
    rows[2]=quote(T+3690001,45003,630000)
    rows[2]['server']=T+3690000
    compare(rows,'later_clock')
    return dict(counts=dict(outcomes),comparisons=sum(outcomes.values()))


def quote_checks():
    valid=[
        dict(got=T+5500,sent=T,server=T),
        dict(got=T,sent=T,server=T+1000),
        dict(got=T+8000,sent=T+5000,server=T),
        dict(got=T,sent=T,server=T-5000)]
    for update in valid:
        q=dict(trio()[0],**update)
        assert a.quote_valid(q) and p.quote_valid(q)
    bad=[dict(got=T+5501,sent=T,server=T),dict(got=T-1,sent=T-1,server=T+1000),
         dict(got=T+8001,sent=T+5000,server=T),dict(got=T+5001,sent=T+5001,server=T),
         dict(sent=T+1),dict(server=T-1),dict(extra=0),dict(expected=True),dict(in_qty=0),
         dict(minimum=45002),dict(minimum=45004),dict(expected=2**64),dict(path='other'),
         dict(status='overrun'),dict(status='http'),dict(status='bad')]
    for update in bad:
        q=dict(trio()[0],**update)
        for v in (a.quote_valid,p.quote_valid):
            reject(lambda:v(q))
    for q in ({},{'status':'late'},{'status':'timeout','in_qty':1,'sent':T,'got':T-1}):
        for v in (a.quote_valid,p.quote_valid):
            reject(lambda:v(q))
    return dict(header_boundaries=len(valid),malformed=len(bad)+3)


def synthetic(blocks):
    obs=[]
    changes=((626129,626130),(626130,626129),(626130,626131),(626128,626128))
    for block in range(blocks):
        for i,symbol in enumerate(a.ASSETS):
            start=T+block*7200000+i*7000
            rows=trio('direct',650000,655000,start)
            if symbol=='JUP':
                rows=trio('direct',*changes[block%4],start)
                if block==4:
                    rows[2]['path']='bridge'
            if symbol=='RAY':
                rows=trio('bridge',702000,700000+block,start)
                if block==4:
                    rows=[dict(status='denied',in_qty=620000,sent=start-50,got=start),None,None]
            if symbol=='PYTH':
                if block==4:
                    rows[1]={'status':'unpriced'}
                elif block<5:
                    rows=[None,None,None]
                else:
                    rows[1]['in_qty']=rows[0]['expected']
            obs.append(dict(asset=symbol,block=block,buy=rows[0],immediate=rows[1],later=rows[2]))
    return obs


def primary(rows):
    result=[]
    for row in rows:
        code=p.measure(row['buy'],row['immediate'],row['later'])
        cells={}
        if code in ('direct','bridge'):
            for case in p.SCENARIOS:
                for n in range(3 if code=='bridge' else 2):
                    cells[case+'_'+str(n)]=p.bounds(row['immediate']['minimum'],row['later']['minimum'],case,n)
        result.append(dict(asset=row['asset'],block=row['block'],code=code,cells=cells))
    return result


def summary_checks():
    cells=0
    for length in (5,10):
        rows=synthetic(length)
        operator=primary(rows)
        assert a.verify(rows,operator)
        cells+=sum(len(x['cells']) for x in operator)
        result=a.summarize(rows)
        assert a.summarize(rows[::-1])==result
        assert a.verify(rows[::-1],operator[::-1])
        period=result['first_five']
        assert period['main']['planned']==15
        assert period['main']['receipt_codes']==dict(direct=4,bridge=4,later_route_change=1,
            buy_denied=1,start_missing=4,immediate_unpriced=1)
        assert period['by_asset']['WSOL']['paths']['direct']['paired']==5
        direct=period['main']['paths']['direct']['costs']['reference_0']
        assert direct['transitions']==dict(immediate_only=1,later_only=1,both=1,neither=1)
        assert direct['margins']['later']==dict(n=4,positive=2,zero=1,negative=1,total=200000,
            maximum=200000,minimum=-100000,removed=200000,remaining=3,
            remaining_positive=1,remaining_total=0)
        assert direct['margins']['difference']['remaining_total']==0
        assert period['main']['paths']['bridge']['costs']['low_2']['passes']['opening85']==0
        empty=period['by_asset']['PYTH']['paths']['bridge']['costs']['low_0']
        assert empty['paired']==0 and empty['margins']['later']['total'] is None
        if length==10:
            main=result['all_ten']['main']
            assert main['planned']==30 and main['authenticated_chain_observations']==0
            assert main['paths']['direct']['paired']==9 and main['paths']['bridge']['paired']==9
            assert result['last_five']['main']['receipt_codes']==dict(direct=5,bridge=5,immediate_wrong_amount=5)
            assert result['all_ten']['by_asset']['WSOL']['planned']==10
        else:
            assert set(result)=={'first_five'}
    assert a.distribution([4,4,0,-1])['remaining_total']==3
    assert a.distribution([-1,-2,0])['removed'] is None
    assert a.distribution([7])['remaining_total'] is None
    rejected=[]
    for name,change in [
            ('wrong_sequence',lambda x:x.reverse()),
            ('wrong_code',lambda x:x[0].update(code='bridge')),
            ('wrong_asset',lambda x:x[0].update(asset='RAY')),
            ('bool_index',lambda x:x[0].update(block=False)),
            ('missing_lot',lambda x:x.pop()),
            ('extra_field',lambda x:x[0].update(gain=0)),
            ('missing_fee_case',lambda x:x[1]['cells'].pop('stress_2')),
            ('additional_deposit',lambda x:x[0]['cells'].update(high_2=x[1]['cells']['high_2'])),
            ('unpaired_gain',lambda x:x[2]['cells'].update(low_0=x[0]['cells']['low_0'])),
            ('one_unit_margin',lambda x:x[0]['cells']['reference_0'].update(initial=1)),
            ('int_pass',lambda x:x[0]['cells']['reference_0'].update(cap80=1)),
            ('float_cost',lambda x:x[0]['cells']['reference_0'].update(later=100000.0)),
            ('one_unit_threshold',lambda x:x[0]['cells']['reference_0'].update(threshold=626129))]:
        changed=deepcopy(operator)
        change(changed)
        reject(lambda:a.verify(rows,changed))
        rejected.append(name)
    reject(lambda:a.verify(rows[:-1]+[rows[0]],operator))
    reject(lambda:a.verify(rows[:-1],operator[:-1]))
    ctl=deepcopy(rows[3])
    ctl['immediate']['path']='bridge'
    reject(lambda:a.classify(ctl))
    return dict(inventory=[20,40],cells=cells,malformed_observations=3,rejected_projections=rejected,
                deletion_checks=['strongest positive','tied strongest','no positive','sole positive','no data'],
                paired_direct=9,paired_bridge=9,paired_control=10)


def run():
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    assert sha(STUDY/'prices.py')==PIN and Path(p.__file__)==STUDY/'prices.py'
    pins={k:sha(STUDY/k) for k in ('Plan.md','Timing.md','prices.py')}
    proof=dict(study=pins,verifier=sha(HERE/'audit.py'),tests=sha(HERE/'challenge.py'),
               costs=money(),classifications=routing(),receipts=quote_checks(),synthetic=summary_checks())
    assert pins=={k:sha(STUDY/k) for k in pins}
    file=HERE/'Proof.json'
    data=(json.dumps(proof,sort_keys=True,indent=2)+'\n').encode('ascii')
    if not file.exists():
        with file.open('xb') as f:
            f.write(data)
    assert file.read_bytes()==data
    print(sha(file),proof['costs']['paired_checks'],proof['classifications']['comparisons'],proof['synthetic']['cells'])


if __name__=='__main__':
    run()
