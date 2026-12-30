"""Supplemental PIP-218 comparison after the independent score. No lead code imported."""
from collections import Counter
import csv
from datetime import UTC, datetime
from decimal import Decimal as D, getcontext
from fractions import Fraction
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

here=Path(__file__).resolve().parent
lead=here.parent
teams=lead.parent
getcontext().prec=95
U=D(1000000)
limit=D('0.0000000000505')
high=D('0.000000000000005')
names={'Adaptive':'moving_size','Monthly':'moving_policy'}
fund=D(40000)
months=[f'2025-{k:02d}' for k in range(8,13)]+[f'2026-{k:02d}' for k in range(1,12)]
windows={'year':months[:12],'next4':months[12:],'full':months}
stats=Counter()


def require(ok,*what):
    if not ok:
        raise ValueError(what)


def check(got,want,scope,tol=limit):
    if isinstance(want,D):
        require(abs(D(got)-want)<=tol,scope,got,want)
    else:
        require(str(got)==str(want),scope,got,want)
    stats[scope]+=1


def record(row,expected,scope,keys=True):
    if keys:
        require(row.keys()==expected.keys(),scope,row.keys(),expected.keys())
    for k,x in expected.items():
        check(row[k],x,scope)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def table(path):
    with path.open(encoding='ascii',newline='') as f:
        return list(csv.DictReader(f))


def stamp(t):
    return datetime.fromtimestamp(int(t),UTC).strftime('%Y-%m-%dT%H:%MZ')


def save(file,obj):
    path=here/file
    raw=(json.dumps(obj,sort_keys=True,indent=2)+'\n').encode('ascii')
    if not path.exists():
        with path.open('xb') as handle:
            handle.write(raw)
    require(path.read_bytes()==raw,'changed output',path.name)
    return digest(path)


def key(row):
    return tuple(row[k] for k in ('calendar','cost','share','mode','policy') if k in row)


def rowkey(row):
    fields=list(key(row))
    for each in ('id','month','window'):
        if each in row:
            fields.append(row[each])
    return tuple(fields)


def index(path):
    rows=table(path) if path.suffix=='.csv' else load(path)
    result={rowkey(r):r for r in rows}
    require(len(result)==len(rows),'row collision',path.name)
    return result


def model(events,share,paid,budget,oracle):
    # Derive the count of whole cents independently on each of the two limits.
    records=[]
    balance=fund
    unit=D('.0031') if paid else D(0)
    factor=D('.996004') if paid else D(1)
    for i,t in enumerate(events):
        raw=float.fromhex(t['ratio_hex'])
        if budget:
            equity=int(balance*U)
            ask_cents=int((balance*share)*100)
            room_cents=(equity-int(20*U*unit))//100000
            principal=D(min(ask_cents,room_cents))/100
            require(principal>0 and (principal+unit*2)*10<=balance,'budget')
            factor_binary=(1-.002*paid)**2
            sale=D(int(int(principal*U)*factor_binary*raw))/U
        else:
            principal=balance*share
            sale=principal*factor*D.from_float(raw)
        potential=sale-principal-unit*2
        keep=not oracle or potential>0
        net=potential if keep else D(0)
        records.append(dict(id=i+1,decision=stamp(t['decision']),asset=t['symbol'],
                    entry=stamp(t['entry']),sale=stamp(t['sale']),reason=t['reason'],ratio_hex=t['ratio_hex'],
                    kept=int(keep),opening=balance,principal=principal if keep else D(0),
                    debit=principal+unit if keep else D(0),credit=sale-unit if keep else D(0),
                    potential=potential,net=net,closing=balance+net))
        balance+=net
    return records


def grouped(records):
    answer=[]
    prior=fund
    cash=fund
    for m in months:
        bought=[item['debit'] for item in records if item['entry'][:7]==m and item['kept']]
        sold=[item for item in records if item['sale'][:7]==m and item['kept']]
        net=sum((item['net'] for item in sold),D(0))
        credits=sum((item['credit'] for item in sold),D(0))
        debits=sum(bought,D(0))
        cash+=credits-debits
        carry=prior+net-cash
        require(abs(carry-sum((item['debit'] for item in records if item['entry'][:7]<=m<item['sale'][:7]),D(0)))<D('1e-75'),'cash')
        answer.append(dict(month=m,opening=prior,buys=len(bought),sales=len(sold),net=net,
                           closing=prior+net,debits=debits,credits=credits,open_debit=carry,cash=cash,
                           gained_4000=int(net>=4000)))
        prior+=net
    return answer


def summary(win,groups,records):
    sub=[r for r in groups if r['month'] in windows[win]]
    trades=[r for r in records if r['sale'][:7] in windows[win]]
    moves=[r['net'] for r in trades if r['kept']]
    start=sub[0]['opening']
    last=sub[-1]['closing']
    goal=4000*len(sub)
    best=max(sub,key=lambda r:r['net'])
    worst=min(sub,key=lambda r:r['net'])
    hits=[r['month'] for r in sub if r['net']>=4000]
    return dict(window=win,start=start,end=last,net=last-start,average_month=(last-start)/len(sub),
                goal_net=goal,goal_end=start+goal,shortfall=goal+start-last,met_average=int(last-start>=goal),
                best=best['month'],best_net=best['net'],worst=worst['month'],worst_net=worst['net'],
                hits=len(hits),months=' '.join(hits),all_months=int(len(hits)==len(sub)),
                available=len(trades),sales=len(moves),skips=len(trades)-len(moves),at_least_100=int(len(moves)>=100),
                winning_sales=sum(v>0 for v in moves),losing_sales=sum(v<0 for v in moves),
                up_months=sum(r['net']>0 for r in sub),down_months=sum(r['net']<0 for r in sub))


def checks():
    independence=load(here/'Independent.json')
    schedules={n:[e for e in table(teams/study/'Sales.csv') if e['case']=='moving' and e['rate']=='standard']
               for n,study in names.items()}
    inputs={p:index(lead/p) for p in load(lead/'Receipt.json')['outputs']}
    cardinalities={p:len(rows) for p,rows in inputs.items()}
    require(cardinalities=={'Decisions.csv':7088,'Months.csv':512,'Summary.csv':96,
        'AtLeast100.json':16,'WithoutBest.csv':8,'Control.csv':16,'Exposure.json':4},'coverage',cardinalities)
    for family,cost in product(names,('standard','free')):
        events=schedules[family]
        yr=[e for e in events if stamp(e['sale'])[:7]<'2026-08']
        paid=cost=='standard'
        root=independence[names[family]][cost]
        bracket=inputs['Exposure.json'].pop((family,cost))['bracket']
        lo,hi=[Fraction(bracket[k+'_fraction']) for k in ('lower','upper')]
        lref,href=[Fraction(root['year_threshold'][k]) for k in ('fails','reaches')]
        require(max(lo,lref)<min(hi,href) and hi-lo==Fraction(1,2**48),'threshold overlap')
        stats['intersecting_brackets']+=1
        for side,s in (('lower',lo),('upper',hi)):
            share=D(s.numerator)/D(s.denominator)
            end=model(yr,share,paid,False,True)[-1]['closing']
            check(bracket[side+'_percent'],share*100,'bracket_fields',high)
            check(bracket[side+'_end'],end,'bracket_fields',high)
            require((end<88000)==(side=='lower'),'wrong threshold sign')
        for pct in ('7.75%','10%'):
            base=(family,cost,pct)
            tag=dict(calendar=family,cost=cost,share=pct)
            share=D(pct[:-1])/100
            saved=root[pct[:-1]]
            for mode,policy in product(('continuous','budget'),('all','oracle')):
                tags=tag|dict(mode=mode,policy=policy)
                prefix=base+(mode,policy)
                rows=model(events,share,paid,mode=='budget',policy=='oracle')
                groups=grouped(rows)
                for row in rows:
                    record(inputs['Decisions.csv'].pop(prefix+(str(row['id']),)),tags|row,'lead_decision_fields')
                for row in groups:
                    record(inputs['Months.csv'].pop(prefix+(row['month'],)),tags|row,'lead_month_fields')
                for w in windows:
                    totals=summary(w,groups,rows)
                    record(inputs['Summary.csv'].pop(prefix+(w,)),tags|totals,'lead_summary_fields')
                    if mode=='continuous':
                        prior=saved['skip' if policy=='oracle' else 'all'][w]
                        record(prior,dict(open=totals['start'],close=totals['end'],net=totals['net'],
                            average=totals['average_month'],count=totals['sales'],best=totals['best'],
                            best_net=totals['best_net'],four=totals['hits'],reaches_average=bool(totals['met_average']),
                            negative=totals['down_months'],flat=len(windows[w])-totals['up_months']-totals['down_months']),
                            'sealed_summary_fields')
                if mode=='continuous':
                    original=saved['skip' if policy=='oracle' else 'all']['monthly']
                    for (m,o,n,c,k),g in zip(original,groups,strict=True):
                        for field,expected in zip((m,o,n,c,k),('month','opening','net','closing','sales'),strict=True):
                            check(field,g[expected],'sealed_month_fields')
                    if policy=='oracle':
                        omission=saved['without_best']['year_1']
                        removed=rows[omission['omitted_index']]
                        record(inputs['WithoutBest.csv'].pop(base),tag|dict(removed_order=removed['id'],asset=removed['asset'],
                           sale=removed['sale'],removed_net=removed['net'],year_end_without=D(omission['close']),
                           remaining_sales=omission['count'],met_average=D(omission['close'])>=88000),'omissions')
            for w,period in (('year',yr),('full',events)):
                optimal=saved['count_constraint'][w]
                constrained=inputs['AtLeast100.json'].pop(base+(w,))
                wanted=tag|dict(window=w,available=len(period),minimum=100,feasible=optimal['eligible'])
                if optimal['eligible']:
                    witness=constrained['kept_1based']
                    require(witness==sorted(set(witness)) and 1<=min(witness)<=max(witness)<=len(period),'count witness')
                    amount=D(optimal['best_end'])
                    obs=model([period[j-1] for j in witness],share,paid,False,False)[-1]['closing']
                    check(obs,amount,'count_replays')
                    check(len(witness),optimal['best_count'],'count_replays')
                    wanted.update(end=amount,net=amount-fund,sales=optimal['best_count'],met_average=optimal['reaches'],
                                  kept_1based=witness)
                record(constrained,wanted,'count_fields')
                passive=D(saved['hold'][w])
                record(inputs['Control.csv'].pop(base+(w,)),tag|dict(window=w,amount=share*fund,idle=40000,
                    sol_net=passive-fund,sol_end=passive),'controls')
    require(all(not x for x in inputs.values()),'uncompared rows')
    return cardinalities


if __name__=='__main__':
    require(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,'environment')
    require(digest(here/'Independent.json')=='714702a620d7e2edb7a775e10c985eff0f7b64297ac6b53e967cc5bfa12305db','independent evidence')
    require(digest(here/'Seal.json')=='976ce3993e8d17da4a4b0447fcc17c237efe331e962ca15f7f888974057e533e','independent seal')
    for file,sha in load(here/'Seal.json')['sources'].items():
        require(digest(teams/file)==sha,'prior calendar',file)
    receipt=load(lead/'Receipt.json')
    require(digest(lead/'Seal.json')==receipt['seal'],'lead seal')
    for file,sha in receipt['outputs'].items():
        require(digest(lead/file)==sha,'lead output',file)
    lock=dict(lead=digest(lead/'Receipt.json'),reader=digest(here/'Receipt.json'),supplement=digest(here/'compare.py'),
              lead_seal=receipt['seal'],independent_seal=digest(here/'Seal.json'))
    seal=save('ComparisonInputs.json',lock)
    print('Supplement',seal)
    if sys.argv[1]!='pin':
        require(seal==sys.argv[1],'comparison inputs')
        coverage=checks()
        print('Agreement',save('Agreement.json',dict(inputs=seal,rows=coverage,verified=dict(stats),
              tolerances=dict(ten_vs_twelve_decimal_fields=str(limit),threshold_fields=str(high)),mismatches=0)))
