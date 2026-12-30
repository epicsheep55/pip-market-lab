"""PIP-48 exact CSV reconciliation. Requires explicit input folder and hash pair."""
from collections import Counter
from contextlib import ExitStack
from datetime import datetime, UTC
from pathlib import Path
import csv
import json
import sys

from reconstruct import A, C, GROUPS, HERE, RATES, account, at, ensure, history, hold, tape
from challenge import PERIODS, compare, coverage, exposure, month
from preflight import digest, seal

TABLES = ('cases','trades','renewals','passive','exposure','coverage','comparisons','signals')
RESULTS = HERE.parent/'results'

def save(name, details):
    destination = HERE/name
    if not destination.exists():
        with destination.open('x',encoding='ascii',newline='\n') as fp:
            json.dump({'utc':datetime.now(UTC).isoformat(),'details':details},fp,sort_keys=True,indent=2)
            fp.write('\n')
    ensure(json.loads(destination.read_bytes())['details']==details,'changed '+name)
    return digest(destination)

def freeze(create=False):
    payload = {'review_calculation':seal(), 'audit_code':digest(HERE/'audit.py')}
    if create:
        return save('adapter.json',payload)
    ensure(json.loads((HERE/'adapter.json').read_bytes())['details']==payload,'adapter seal mismatch')
    return digest(HERE/'adapter.json')

class Tables:
    def __init__(self,stack,folder):
        self.tables = {n:csv.DictReader(stack.enter_context((folder/(n+'.csv')).open(
                       'r',encoding='ascii',newline=''))) for n in TABLES}
        self.counts = Counter()
        self.fields = Counter()
        self.lookup = {}
        for n in ('coverage','comparisons','passive'):
            keys = ['group','window']
            if n=='coverage': keys.append('symbol')
            if n=='passive': keys.extend(('scenario','reference'))
            mapped = {}
            for row in self.tables[n]:
                key=tuple(row[k] for k in keys)
                ensure(key not in mapped,'duplicate key in '+n)
                mapped[key]=row
            self.lookup[n]=(keys,mapped)
    def row(self,name,prediction):
        if name in self.lookup:
            keys,mapping = self.lookup[name]
            actual = mapping.pop(tuple(prediction[k] for k in keys),None)
        else:
            actual = next(self.tables[name],None)
        self.counts[name]+=1
        label = f'{name} row {self.counts[name]}'
        ensure(actual is not None,label+' missing')
        ensure(actual.keys()==prediction.keys(),label+' unexpected columns '+str(actual.keys()^prediction.keys()))
        for key,value in prediction.items():
            target = '' if value is None else str(value)
            ensure(actual[key]==target,f'{label} {key} expected {target!r} observed {actual[key]!r}')
            self.fields[name]+=1
    def finish(self):
        for name,reader in self.tables.items():
            ensure(next(reader,None) is None,'extra '+name)
        for name,(_,mapping) in self.lookup.items():
            ensure(not mapping,'unused '+name)
        for name,count in dict(cases=216,passive=48,coverage=64,comparisons=6,signals=2*(C-A)//6).items():
            ensure(self.counts[name]==count,'bad count '+name)
        return {'rows':dict(self.counts),'cells':dict(self.fields)}

def cover_rows(group,window,series,scores,tab):
    a,b = (0,A) if window=='warmup' else PERIODS[window]
    data = coverage(series,scores,a,b) if a else None
    first = []
    found = 0
    for sym,(op,_,_) in series.items():
        n = op[a:b].count(0.)
        found += b-a-n
        if n: first.append(at(op.index(0.,a,b)))
        tab.row('coverage',dict(group=group,window=window,symbol=sym,hours=b-a,usable=b-a-n,
                missing=n,first_gap=first[-1] if n else None,histories=data['decisions'] if data else 0,
                complete=data['names'][sym]['complete'] if data else 0,reviews=None,quorum=None,
                leaders=None,adequate=None))
    total = len(series)*(b-a)
    tab.row('coverage',dict(group=group,window=window,symbol='ALL',hours=total,usable=found,
            missing=total-found,first_gap=min(first,default=None),
            histories=len(series)*data['decisions'] if data else 0,complete=data['complete'] if data else 0,
            reviews=data['decisions'] if data else 0,quorum=data['quorum'] if data else 0,
            leaders=data['signals'] if data else 0,adequate=data['adequate'] if data else None))
    return data

def passive_fields(series,first,end,rate):
    h=hold(series,first,end-1,rate)
    paid = first[2]+RATES[rate][1] if first and series[first[0]][0][first[1]] else (0 if first else None)
    h.update(terminal_cash=h.pop('cash'),paid=paid,
             received=h['net']+paid if h['net'] is not None else None,
             unresolved='no_purchase' if not first else 'missing_bar' if h['missing_hours'] else '')
    return h

def criteria(paths,holds,cov,window):
    result = compare(paths,holds,cov,window)
    result.update(cash_net=0,first_symbol=holds['standard','first']['symbol'],
                  unpriced_active=sum(x['net'] is None for x in paths.values()),
                  unpriced_passive=sum(x['net'] is None for x in holds.values()),
                  coverage_adequate=result.pop('adequate'),all_outcomes_known=result.pop('all_known'),
                  full_count_met=window!='full' or result['at_least_100'],
                  passes_with_100=result['passes'] and result['at_least_100'])
    fields = ('coverage_adequate','all_outcomes_known','full_count_met','any_extension','fewer_sales',
              'lower_friction','beat_cash','beat_fixed','beat_btc','beat_first','stress_positive',
              'sale15_positive','drop_best_sale','drop_best_month','drop_best_asset','exclusions_positive')
    result.update(failures='|'.join(k for k in fields if result[k] is False),
                  undefined='|'.join(k for k in fields if result[k] is None))
    return result

def examine(tapes,tab):
    summary={}
    for g in ('next','upper'):
        series=tapes[g]
        scores=history(series,A,C)
        cover_rows(g,'warmup',series,scores,tab)
        for i,values in scores.items():
            qualifies = sorted([k for k in values if values[k]>0],key=lambda k:(-values[k],k))
            tab.row('signals',dict(group=g,decision=at(i),first_bar=at(i-168),latest_bar=at(i-1),
                    observed=len(values),eligible='|'.join(sorted(values)),ranked='|'.join(qualifies),
                    leader=qualifies[0] if qualifies and len(values)>=4 else ''))
        summary[g]={}
        for window,(a,b) in PERIODS.items():
            cohort=dict(group=g,window=window)
            cov=cover_rows(g,window,series,scores,tab)
            paths,holds={},{}
            for rate in ('standard','stress','lower','sale15'):
                for mode,omit in [('fixed',''),('renew','')]+[('renew',n) for n in GROUPS[g]]:
                    key=dict(**cohort,rule=mode,scenario=rate,omitted=omit)
                    result,sales,logs,first=account(series,scores,a,b,rate,mode=='renew',omit)
                    marks=exposure(series,sales,result,rate,a,b)
                    paths[mode,rate,omit]=result
                    tab.row('cases',dict(**key,start=month(a),end=month(b),**result))
                    for table,events in (('trades',sales),('renewals',logs),('exposure',marks)):
                        for event in events: tab.row(table,{**key,**event})
                    if mode=='renew' and not omit:
                        for label,bars,purchase in [('btc',tapes['upper'],('BTCUSDT',a+1,620000)),
                                                     ('first',series,first)]:
                            h=passive_fields(bars,purchase,b,rate)
                            tab.row('passive',dict(**cohort,scenario=rate,reference=label,**h))
                            holds[rate,label]=h
            record=criteria(paths,holds,cov,window)
            tab.row('comparisons',dict(**cohort,**record))
            summary[g][window]=record
    return summary

def lead_receipt(summary,proofs,ledgers,tapes,hashes):
    def stored(name):
        return json.loads((HERE.parent/name).read_bytes())['sealed']
    base=HERE.parent
    design=stored('plan.json')
    ensure(design['design']==digest(base/'Protocol.md') and design['seal']==digest(base/'seal.py'),
           'lead design changed')
    for name,record in design['prior'].items():
        ensure(name in ('../hold_extension/Protocol.md','../hold_extension/freeze.py',
                        '../hold_extension/score.py','../../engine/rules.py'),'unexpected source')
        ensure(digest(base/name)==record,'prior source mismatch')
    expected={'plan':digest(base/'plan.json'),'preflight':digest(base/'synthetic.json'),
              'code':{n:digest(base/n) for n in ('transfer.py','preflight.py')}}
    ensure(stored('code.json')==expected,'lead code changed')
    ensure(stored('synthetic.json')['source']==expected['code'],'lead tests source')
    wins={g:{w:r['passes'] for w,r in group.items()} for g,group in summary.items()}
    passes={g:all(w.values()) for g,w in wins.items()}
    decision=dict(primary='next',by_window=wins,by_group=passes,both_pass=all(passes.values()))
    outputs={n+'.csv':dict(rows=proofs['rows'][n],sha256=ledgers[n+'.csv']) for n in TABLES}
    inputs={g+'.csv':dict(rows=sum(C-p[0].count(0.) for p in v.values()),
                         sha256=hashes[g]) for g,v in tapes.items()}
    actual=stored('results/receipt.json')
    ensure(actual==dict(code=digest(base/'code.json'),output=outputs,inputs=inputs,decision=decision),
           'lead receipt mismatch')
    return digest(RESULTS/'receipt.json')

def verify(directory,hashes):
    adapter = freeze()
    sources={k:directory/(k+'.csv') for k in GROUPS}
    def check_sources():
        ensure({g:digest(p) for g,p in sources.items()}==hashes,'market file mismatch')
    check_sources()
    tapes={}
    for g,p in sources.items():
        with p.open('r',encoding='ascii',newline='') as fp:
            tapes[g]=tape(fp,g)
    def ledgers():
        return {table+'.csv':digest(RESULTS/(table+'.csv')) for table in TABLES}
    before=ledgers()
    with ExitStack() as stack:
        tab=Tables(stack,RESULTS)
        summary=examine(tapes,tab)
        proofs=tab.finish()
    check_sources()
    ensure(before==ledgers(),'changed ledgers')
    ensure(freeze()==adapter,'changed adapter')
    lead=lead_receipt(summary,proofs,before,tapes,hashes)
    print(save('receipt.json',dict(adapter=adapter,lead=lead,inputs=hashes,ledgers=before,
                                  **proofs,summary=summary)))
    print(proofs)

if __name__=='__main__':
    if sys.argv[1:]==['--seal']:
        print(freeze(True))
    elif len(sys.argv)==5 and sys.argv[1]=='--review':
        verify(Path(sys.argv[2]),dict(upper=sys.argv[3],next=sys.argv[4]))
    else:
        raise SystemExit('Use --seal, or --review INPUT_FOLDER UPPER_SHA256 NEXT_SHA256 after release.')

