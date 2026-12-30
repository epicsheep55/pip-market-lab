"""Independent PIP-18 public comparison audit. Run under Python 3.12 -B -I -S from the lab."""
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
FIELD = LAB / 'field'
PREFIX = '5c18b4107b2c808de7b9f86741b170ba357c3b90d49368d73aeb135ec1012069'
ORDER = 'a0b123'
UNIT = 1_000_000
PRINCIPAL = 620_000
CEILING = 800_000
SOL = {'majors':'SOLUSDT', 'solana':'SOLUSDC'}
VARIANTS = {'spread':(1000,0), 'standard':(998,3100), 'stress':(995,6200)}


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def utc(text):
    return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp())


ASOF = {'a':utc('2026-12-27T21:00'), 'b':utc('2026-12-28T03:00')}
WHEN = {str(n):[t,t+120] for n in range(4)
        for t in (utc('2026-12-27T22:05')+n*21600,)}
WHEN.update(a=[utc('2026-12-27T21:08'),utc('2026-12-27T21:50')],
            b=[utc('2026-12-28T03:24:30'),utc('2026-12-28T03:37:59')])


def object_pairs(pairs):
    obj = dict(pairs)
    check(len(obj) == len(pairs),'duplicate JSON field')
    return obj


def decode(blob):
    return json.loads(blob,parse_float=Decimal,object_pairs_hook=object_pairs,
                      parse_constant=lambda _:check(False,'nonfinite number'))


def digest(blob):
    return sha256(blob).hexdigest()


def checked_blob(path, wanted):
    check(type(wanted) is str and re.fullmatch('[0-9a-f]{64}',wanted),'invalid SHA-256')
    check(path.is_file() and path.resolve() == path,'missing or redirected input')
    blob = path.read_bytes()
    check(digest(blob) == wanted,'incorrect SHA-256 for '+path.name)
    return blob


def strict(a,b,path='result'):
    check(type(a) is type(b),'wrong type in '+path)
    if type(a) is dict:
        check(a.keys()==b.keys(),'wrong fields in '+path)
        for k,v in a.items():
            strict(v,b[k],path+'.'+k)
    elif type(a) is list:
        check(len(a)==len(b),'wrong length in '+path)
        for n,(x,y) in enumerate(zip(a,b,strict=True)):
            strict(x,y,path+'.'+str(n))
    else:
        check(a==b,'mismatch in '+path)


def numeric(x):
    check(type(x) in (int,Decimal) and x>0,'bad timestamp')
    return x


def price(text):
    check(type(text) is str and re.fullmatch(r'[0-9]{1,20}(?:[.][0-9]{1,18})?',text),
          'invalid price or displayed size')
    value = Fraction(text)
    check(value>0,'nonpositive price or displayed size')
    return value


def stage_timing(key,begin,snapshot,study):
    low,high = WHEN[key]
    check(begin['stage']==snapshot['stage']==key and
          begin['plan']==snapshot['plan']==study,'incorrect stage or study')
    prior = numeric(begin['at'])
    done = numeric(snapshot['done'])
    check(low<=prior<=done<=high,'stage outside time window')
    attempts = snapshot['attempts']
    check(type(attempts) is list,'attempts')
    for attempt in attempts:
        start = numeric(attempt['at'])
        finish = numeric(attempt['end'])
        check(prior<=start<=finish<=done,'call order')
        check(type(attempt['status']) is int,'response code')
        prior=finish
    if key in ('a','b','0','1'):
        methods = (['klines']*14 if key in ASOF else ['exchangeInfo','ticker/24hr'])
    else:
        methods=['ticker/24hr']
    strict(methods,[a['method'] for a in attempts],'attempt methods')
    for a in attempts:
        if a['status']==200:
            check(re.fullmatch('[0-9a-f]{64}',a['digest']),'payload digest')
    if key in ASOF or key in ('0','1'):
        check(snapshot['halt'] is False and all(a['status']==200 for a in attempts),'prefix status')
    if key not in ASOF and snapshot['ticks']:
        received = numeric(snapshot['receipt'])
        check(attempts[-1]['status']==200 and attempts[-1]['end']==received<=done,
              'ticker receipt order')


def verify_week(key,snapshot,universe):
    boundary = ASOF[key]
    check(snapshot['asof']==boundary and boundary < WHEN[key][0],'signal boundary')
    check(set(snapshot['bars']) == set(universe),'basket membership')
    active=[]
    for name in universe:
        rows=snapshot['bars'][name]
        check(len(rows)==168,'incomplete history')
        for i,row in enumerate(rows):
            hour=(boundary-(168-i)*3600)*1000
            check(len(row)==12 and row[0]==hour and row[6]==hour+3599999,'not a completed hour')
            o,h,l,c=(price(px) for px in row[1:5])
            check(l<=min(o,c)<=max(o,c)<=h,'inconsistent OHLC')
            check(type(row[8]) is int and row[8]>=0,'trade count')
        if all(row[8]>0 and Fraction(row[5])>0 for row in rows):
            active.append(name)
    strict(active,snapshot['priced'],'active symbols')
    strict({s:'no full active week' for s in universe if s not in active},snapshot['notes'],'week notes')
    check(set(snapshot['picks'])==set(SOL),'basket labels')
    for basket,symbols in snapshot['picks'].items():
        check(len(symbols)==12 and all(
            s is None or (s in active and s.endswith(SOL[basket][-4:])) for s in symbols),
            'invalid historical selection')


def tick(snapshot,symbol):
    raw=snapshot['ticks'].get(symbol)
    if raw is None:
        check(symbol not in snapshot['ticks'],'null quote')
        return None
    check(type(raw) is list and len(raw)==5 and type(raw[0]) is int,'ticker shape')
    stamp=raw[0]
    bid,ask,bid_size,ask_size=map(price,raw[1:])
    check(bid<=ask,'crossed order book')
    age=1000*numeric(snapshot['receipt'])-stamp
    check(0<=age<=90000,'stale or future quote')
    return stamp,bid,ask,bid_size,ask_size


def capacity(text):
    minimum=price(text)*UNIT
    if minimum>CEILING:
        return 'above ceiling'
    if minimum>PRINCIPAL:
        return 'above principal'
    return 'at or below principal'


def settle(ask,ask_size,bid,bid_size):
    result={}
    for label,(retained,fee) in VARIANTS.items():
        quantity=Fraction(PRINCIPAL,UNIT)/ask
        after=quantity*Fraction(retained,1000)
        if quantity>ask_size or after>bid_size:
            result[label]=None
            continue
        proceeds=after*bid*Fraction(retained,1000)*UNIT
        result[label]=proceeds.numerator//proceeds.denominator-PRINCIPAL-2*fee
    return result


def instrument(name,start,exit_key,stages):
    result = dict(symbol=name,minimum=None,capacity='unknown',price='waiting',net={})
    if start is None:
        return result
    first=tick(start,name)
    check(first is not None,'missing opening quote in frozen sample')
    stamp,_,ask,_,ask_qty=first
    check(ask*ask_qty*UNIT>=PRINCIPAL,'opening depth')
    minimum=start['min'][name]
    result.update(ask=start['ticks'][name][2],ask_ms=stamp,minimum=minimum,
                  capacity=capacity(minimum),price='waiting for sale')
    if exit_key not in stages:
        return result
    finish=stages[exit_key]
    if finish is None:
        result['price']='closing window missed'
        return result
    last=tick(finish,name)
    if last is None:
        result['price']='exit missing'
        return result
    end,bid,_,bid_qty,_=last
    check(end>stamp and finish['receipt']>start['receipt'],'exit must follow entry')
    net=settle(ask,ask_qty,bid,bid_qty)
    result.update(bid=finish['ticks'][name][1],bid_ms=end,duration_ms=end-stamp,
                  price='exit depth' if None in net.values() else 'priced',net=net)
    return result


def comparison(stages,raw,study):
    windows=[]
    for idx,key in enumerate(ASOF):
        if key not in stages:
            continue
        signal=stages[key]
        picks=sorted({name for book in signal['picks'].values() for name in book if name})
        opening=stages.get(str(idx))
        prices={s:instrument(s,opening,str(idx+2),stages) for s in sorted(set(picks)|set(SOL.values()))}
        rows=[]
        for basket,benchmark in SOL.items():
            base=prices[benchmark]['net'].get('standard')
            for i,name in enumerate(signal['picks'][basket],1):
                net=prices[name]['net'].get('standard') if name else 0
                vs=None if net is None or base is None else net-base
                rows.append(dict(basket=basket,id=i,chosen=name,net=net,vs_sol=vs,
                                 capacity=prices[name]['capacity'] if name else 'cash'))
        windows.append(dict(start=key,asof=signal['asof'],available=signal['priced'],
                            missing=signal['notes'],mood=signal['mood'],picks=picks,choices=rows,prices=prices))
    return dict(windows=windows,raw=raw,study=study,unit='USD millionths',
                distinct_selection_windows=sum(len(w['picks']) for w in windows),
                closed_for_promotion=0,orders=0,eligible_pilot_count=0)


def stage_check(key,begin,snapshot,study,universe):
    stage_timing(key,begin,snapshot,study)
    if key in ASOF:
        verify_week(key,snapshot,universe)
        return
    ticks=snapshot['ticks']
    check(type(ticks) is dict and set(ticks)<=set(universe),'tick symbols')
    if key in '01':
        strict(set(ticks),set(universe),'opening tick list')
        strict(set(snapshot['min']),set(universe),'entry minimum list')
        for minimum in snapshot['min'].values():
            price(minimum)
    else:
        check('min' not in snapshot,'unexpected exit minimum')
    if snapshot['attempts'][-1]['status']==200 and snapshot['halt'] is False:
        strict({s:'stale or invalid' for s in universe if s not in ticks},
               snapshot['notes'],'missing quote notes')
    else:
        check(not ticks,'failed or halted stage supplied prices')
    for symbol in ticks:
        tick(snapshot,symbol)


def held():
    """The first five snapshots and four captured stages are precommitted inputs."""
    fixed=decode(checked_blob(HERE/'Prefix.json',PREFIX))
    check(set(fixed)==({'Field.md','Design.json','calculation.json'}|
                        {f'comparison-{n}.json' for n in range(1,6)}|
                        {f'{head}{k}.json' for k in 'a0b1' for head in ('','began-')}),
          'unexpected prefix inventory')
    data={}
    for f,sha in fixed.items():
        raw=checked_blob(FIELD/f,sha)
        if f.endswith('.json'):
            data[f]=decode(raw)
    study=fixed['Design.json']
    design=data['Design.json']
    terms=design['terms']
    check(terms['code']['Field.md']==fixed['Field.md'] and
          data['calculation.json']['study']==study,'study provenance')
    strict(WHEN,terms['windows'],'declared UTC windows')
    universe=terms['symbols']
    check(len(set(universe))==len(universe)==14,'frozen roster')
    check(design['frozen']<=data['began-a.json']['at'] and
          data['a.json']['done']<=data['calculation.json']['time']<data['began-0.json']['at'],
          'choice or calculation order')
    stages={}
    raw={}
    prior=design['frozen']
    for n,key in enumerate(ORDER[:5],1):
        if key=='2':
            check(not (FIELD/'2.json').exists() and not (FIELD/'began-2.json').exists(),
                  'previously missed close changed')
            stages[key]=None
            raw[key]='missing'
        else:
            snap=data[key+'.json']
            begin=data['began-'+key+'.json']
            check(prior<begin['at'],'stage order')
            stage_check(key,begin,snap,study,universe)
            prior=snap['done']
            stages[key]=snap
            raw[key]=fixed[key+'.json']
        want=comparison(stages,dict(raw),study)
        strict(want,data[f'comparison-{n}.json'],f'comparison-{n}')
    return stages,raw,study,universe,want


def outcomes(values):
    seen=[x for x in values if x is not None]
    return dict(priced=len(seen),missing=len(values)-len(seen),positive=sum(v>0 for v in seen),
                zero=seen.count(0),negative=sum(v<0 for v in seen),
                minimum=min(seen,default=None),maximum=max(seen,default=None))


def aggregate(comp,stages):
    rows=[x for w in comp['windows'] for x in w['choices']]
    selected=[x for x in rows if x['chosen'] is not None]
    idle=[x for x in rows if x['chosen'] is None]
    unique=[w['prices'][s] for w in comp['windows'] for s in w['picks']]
    controls=[w['prices'][s] for w in comp['windows'] for s in SOL.values()]
    opening=[price(m)*UNIT for i in '01' for m in stages[i]['min'].values()]
    minimum_counts=Counter(int(m) for m in opening)
    check(all(v.denominator==1 for v in opening),'minimum not integral in millionths')
    check((len(rows),len(idle),len(selected),len(unique))==(48,43,5,4),'selection totals')
    check(all(q['capacity']=='above ceiling' for q in unique+controls) and
          all(m>CEILING for m in opening),'frozen minimum changed')
    offsets=[]
    for w in comp['windows']:
        reports=w['prices'].values()
        durations=[q['duration_ms'] for q in reports if 'duration_ms' in q]
        offsets.append(dict(start=w['start'],cash=sum(x['chosen'] is None for x in w['choices']),
                    selected=sum(x['chosen'] is not None for x in w['choices']),
                    distinct=len(w['picks']),status=dict(Counter(q['price'] for q in reports)),
                    min_quote_interval_ms=min(durations,default=None),
                    max_quote_interval_ms=max(durations,default=None),
                    standard_sol={b:w['prices'][sym]['net'].get('standard') for b,sym in SOL.items()}))
    return dict(unit='USD millionths',rows=len(rows),cash_rows=len(idle),
                selected_rows=len(selected),distinct_selection_windows=len(unique),
                repeated_selection_rows=len(selected)-len(unique),tracked_sol_windows=len(controls),
                opening_minimums={str(k):v for k,v in sorted(minimum_counts.items())},
                observed_minimum_checks=len(opening),
                at_or_below_principal=sum(m<=PRINCIPAL for m in opening),
                at_or_below_ceiling=sum(m<=CEILING for m in opening),
                selected_above_ceiling=sum(r['capacity']=='above ceiling' for r in selected),
                distinct_above_ceiling=sum(q['capacity']=='above ceiling' for q in unique),
                standard_selected_rows=outcomes([r['net'] for r in selected]),
                standard_cash_rows=outcomes([r['net'] for r in idle]),
                selected_vs_sol=outcomes([r['vs_sol'] for r in selected]),
                cash_vs_sol=outcomes([r['vs_sol'] for r in idle]),
                distinct_by_variant={v:outcomes([r['net'].get(v) for r in unique]) for v in VARIANTS},
                baseline_by_variant={v:outcomes([r['net'].get(v) for r in controls]) for v in VARIANTS},
                window_counts=offsets,orders=0,closed_for_promotion=0,eligible_pilot_count=0)


def final_check(expected):
    report=decode(checked_blob(FIELD/'comparison-6.json',expected))
    stages,raw,study,universe,_=held()
    stage3=report['raw']['3']
    receipt_file=FIELD/'3.json'
    begin_file=FIELD/'began-3.json'
    start_hash=None
    if stage3=='missing':
        check(not receipt_file.exists() and not begin_file.exists(),'missing stage has evidence')
        check(datetime.now(timezone.utc).timestamp()>=WHEN['3'][1],'premature missing stage')
        stages['3']=None
    else:
        last=decode(checked_blob(receipt_file,stage3))
        start_hash=digest(begin_file.read_bytes())
        began=decode(checked_blob(begin_file,start_hash))
        check(stages['1']['done']<WHEN['2'][0]<WHEN['2'][1]<began['at'],'stage chronology')
        stage_check('3',began,last,study,universe)
        stages['3']=last
    raw['3']=stage3
    rebuilt=comparison(stages,raw,study)
    strict(rebuilt,report,'comparison-6')
    return dict(scope='Public fixed-time price illustrations only',comparison_sha256=expected,
                verifier_sha256=digest(Path(__file__).read_bytes()),prefix_sha256=PREFIX,
                study_sha256=study,opening_and_closing_inputs=raw,
                final_begin_sha256=start_hash,counts=aggregate(rebuilt,stages))


def run(expected):
    check(LAB==Path.cwd().resolve(),'use work/pip-lab-v1 as the current directory')
    check(type(expected) is str and re.fullmatch('[a-fA-F0-9]{64}',expected),'expected SHA-256')
    result=final_check(expected.lower())
    strict(result,final_check(expected.lower()),'inputs changed during verification')
    raw=(json.dumps(result,sort_keys=True,indent=2)+'\n').encode('ascii')
    target=HERE/'Receipt.json'
    if target.exists():
        check(target.read_bytes()==raw,'prior receipt differs')
    else:
        with target.open('xb') as fp:
            fp.write(raw)
    check(target.read_bytes()==raw,'receipt readback')
    print('48 rows verified. Receipt SHA-256',digest(raw))


if __name__=='__main__':
    try:
        check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and
              sys.dont_write_bytecode,'requires Python 3.12 -B -I -S')
        check(len(sys.argv)==2,'supply only the expected comparison-6 SHA-256')
        run(sys.argv[1])
    except (ValueError,ArithmeticError,KeyError,TypeError,IndexError,OSError) as error:
        raise SystemExit('Verification refused. '+str(error)) from None
