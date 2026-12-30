"""Read only saved exact-date observations and transaction receipts."""
from datetime import date
import sys, re, csv, io
from pathlib import Path
from collections import Counter
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from market_source import safe,digest,obj,encode,write_or_check,check,runtime,iso,REV,PREFIX,urlsplit,parse_qsl,finish
from sessions import LAST,OBSERVED,sessions
from basis import Row,asdate,numeric,BASE,SYMBOLS,fmt
from index_review import metadata,source,PINS as INDEX_PINS
from snapshot_review import expect_rejection
DATA=HERE.parent/'discrete'
RAW=DATA/'raw'
LOCKS={
 'DiscreteReviewPlan.md':'2c8429bbc54b4b31de312f2666cfaa357b85cc271816ee2de287788f4405018c',
 '../discrete/Plan.md':'0930fddd8775c5ddbc6446533f28496e9a52f9e1783d7b3db2829bdad4b6ec1d',
 '../discrete/collect.py':'1f59ea0ad2c1a050f3c5f943ad09cdc98f2d5e85f3c58620cb6128e2390d345f',
 'IndexReview.json':'c908eb3824206bc6679392073f56ae3ad4196a6e8dfc4b16b18c0393170c62dd',
 'SnapshotReview.json':'d1935c5952dea1d1e2c3599d04876145a7286b702ef550fe991c366687d04762',
 'MarketSource.json':'188d90cb7227efc5aa6beb5f0e0b922284082a298dd4641b0b146be04b1f4510',
 'SessionProof.json':'5ec6e1f0deeabbcd39fb2f3bfa5872e4842e181e29598023abca911955fd9ee8',
 'basis.py':'16bb16c631b55f3a778a8b90fed2046bd40be4d93295228c8ea09d0922978508',
 'sessions.py':'a9f463f495d429711b0c056409ec13720d85da5994ecab2af6ebb49009634cef',
}
FIRST=date(2014,12,31)
ALL=sessions(FIRST,LAST)
DAYS=[d for d in ALL if d<=OBSERVED]
ENDS=[a for a,b in zip(ALL,ALL[1:]) if a<=OBSERVED and a.month!=b.month]
SPLITS={(date(2021,7,20),'NVDA'):4,(date(2022,7,18),'GOOGL'):20,(date(2024,6,10),'NVDA'):10}
OLD={d:DAYS[DAYS.index(d)-1] for d,_ in SPLITS}
ANCHORS=sorted({FIRST,OBSERVED,date(2024,12,31),date(2025,12,31),*OLD,*OLD.values()})
EXPECTED={(d,s) for d in DAYS for s in SYMBOLS}
def groups():
    batches={'anchor':ANCHORS,'splits':None,'dividends':None,'months':sorted(set(ENDS)-set(ANCHORS))}
    reverse=sorted(set(DAYS)-set(ANCHORS)-set(ENDS),reverse=True)
    for j in range(0,len(reverse),148):
        batches['keys_'+str(j//148+1).zfill(2)]=list(reversed(reverse[j:j+148]))
    check((len(ANCHORS),len(batches['months']),len(reverse),len(batches))==(10,141,2864,24),'batches')
    check(sorted(d for dates in batches.values()if dates for d in dates)==DAYS and len(EXPECTED)==9045,'disjoint')
    return batches
BATCHES=groups()
def prior():
    for k,h in LOCKS.items():check(digest(safe((HERE/k).resolve()))==h,'pinned '+k)
    from market_source import audit
    r,data=audit()
    check(encode(r)==safe(HERE/'MarketSource.json')and not data and r['stopped'],'original receipts')
    idx=HERE.parent/'investigation'
    files={k:safe(idx/k)for k in INDEX_PINS}
    check({k:digest(v)for k,v in files.items()}==INDEX_PINS,'index')
    b=obj(files['metadata/indexes.record'])
    source(obj(files['metadata/indexes.start']),b,obj(safe(HERE.parent/'longer/q2026.record'))['end'])
    metadata(obj(files['metadata/indexes.json']))
    return b['end']
def expected(k):
    prefix="SELECT DOLT_HASHOF('master') AS revision, act_symbol, "
    names="act_symbol IN ('SPY','NVDA','GOOGL')"
    if BATCHES[k]:
        literal=','.join("'"+str(d)+"'"for d in BATCHES[k])
        return prefix+"\x60date\x60, \x60close\x60 FROM ohlcv WHERE \x60date\x60 IN ("+literal+") AND "+names+" ORDER BY \x60date\x60, act_symbol"
    fields='to_factor, for_factor'if k=='splits'else 'amount'
    return prefix+'ex_date, '+fields+' FROM \x60'+k[:-1]+'\x60 WHERE '+names+" AND ex_date BETWEEN '2014-12-31' AND '2026-12-28' ORDER BY act_symbol, ex_date"
def start(k,a,previous):
    check(a['host']=='www.dolthub.com' and a['approved']is False and type(a['start'])is int,'origin')
    check(all(a[f]is None for f in ('code','restriction','status','rows','error')) and previous+3000<=a['start'],'clock')
    p=urlsplit(a['path'])
    check(not (p.netloc or p.fragment or p.scheme) and p.path==PREFIX+'sql' and len(a['path'])<=3800,'endpoint')
    check(parse_qsl(p.query,keep_blank_values=True,strict_parsing=True)==[('ref','master'),('q',expected(k))],'exact command '+k)
def parse(k,data):
    check(type(data)is dict and set(data)=={'data'},'envelope')
    x=data['data']
    check(type(x)is dict and x.get('status')=='success' and not x.get('message') and not x.get('warnings'),'status')
    names={'splits':['ex_date','to_factor','for_factor'],'dividends':['ex_date','amount']}.get(k,['date','close'])
    check([c['name']for c in x['columns']]==['revision','act_symbol',*names],'wrong fields')
    rows=x['rows']
    check(type(rows)is list and 0<len(rows)<1000,'limit')
    result={}
    for row in rows:
        check(type(row)is list and len(row)==len(names)+2 and all(type(v)is str for v in row),'row type')
        rev,s,dt,*fields=row
        check(rev==REV and s in SYMBOLS,'identity')
        d=asdate(dt)
        check((d,s) not in result,'duplicate')
        check(d in BATCHES[k] if BATCHES[k] else FIRST<=d<=OBSERVED,'date membership')
        check(all(re.fullmatch(r'[0-9]{1,9}(?:\.[0-9]{1,12})?',v)for v in fields),'format')
        values=tuple(numeric(v)for v in fields)
        result[d,s]=values
    check(list(result)==sorted(result,key=lambda a:a if BATCHES[k]else a[::-1]),'source ordering')
    return result
def audit_keys():
    last=prior()
    total=39957
    blobs={p.name:safe(p)for p in RAW.iterdir()}
    hashes={n:digest(b)for n,b in blobs.items()}
    calls={}
    tables={'prices':{},'splits':{},'dividends':{}}
    state='in progress'
    for k in BATCHES:
        if k+'.start'not in blobs:break
        a=obj(blobs.pop(k+'.start'))
        start(k,a,last)
        info={'start':iso(a['start']),'gap_ms':a['start']-last,'accepted':False}
        if BATCHES[k]:
            info.update(expected=3*len(BATCHES[k]),first=str(BATCHES[k][0]),last=str(BATCHES[k][-1]))
        calls[k]=info
        if k+'.record'not in blobs:
            state='claimed only'
            break
        b=obj(blobs.pop(k+'.record'))
        ok=finish(k,a,b)
        last=b['end']
        total+=b['nbytes']
        info.update(end=iso(last),duration_ms=last-a['start'],status=b['status'],http=b['code'],
                    nbytes=b['nbytes'],error=b['error'],reason_terms=b.get('categories',[]),restriction=b.get('restriction'))
        if not ok:
            state='stopped'
            break
        raw=blobs.pop(k+'.json')
        check(len(raw)==b['nbytes'] and digest(raw)==b['sha256'],'body identity')
        check(b['status']=='success' and b.get('categories',[])==[],'request accepted')
        items=parse(k,obj(raw))
        check(len(items)==b['rows'],'row count')
        table=tables['prices'if BATCHES[k]else k]
        check(not (table.keys() & items.keys()),'overlapping batches')
        table.update(items)
        info.update(accepted=True,rows=len(items))
        if BATCHES[k]:
            info['missing']=info['expected']-len(items)
    else:state='all responses'
    check(not blobs,'unexpected further requests')
    check(total<50_000_000 and 8+len(calls)<=34,'total')
    requested={(d,s) for k in calls if BATCHES[k]for d in BATCHES[k]for s in SYMBOLS}
    complete={(d,s)for k,item in calls.items()if BATCHES[k] and item['accepted']for d in BATCHES[k]for s in SYMBOLS}
    avail=set(tables['prices'])
    check(avail<=complete<=requested<=EXPECTED,'coverage')
    counts={'available':len(avail),'unrequested':len(EXPECTED-requested),'missing_from_accepted':len(complete-avail),
            'request_without_accepted_response':len(requested-complete)}
    check(sum(counts.values())==len(EXPECTED),'missing total')
    report=dict(calls=calls,files=hashes,price_coverage=counts,total_study_attempts=8+len(calls),total_observed_bytes=total,revision=REV,
        prior_attempts=8,plan=LOCKS,reader=digest(safe(Path(__file__))),state=state,unused=[k for k in BATCHES if k not in calls],
        accepted_splits=len(tables['splits']),accepted_dividends=len(tables['dividends']),network_reads_by_reviewer=0)
    return report,tables
def mutate(name):
    b=safe(RAW/(name+'.json'))
    count=0
    for j,value in enumerate(('b'*32,'GOOG','2014-12-24','-1')):
        data=obj(b)
        data['data']['rows'][0][j]=value
        count+=expect_rejection(parse,name,data)
    for value in ('NaN','Infinity','0.001e5','15.09a',''):
        data=obj(b)
        data['data']['rows'][0][3]=value
        count+=expect_rejection(parse,name,data)
    data=obj(b)
    data['data']['rows']*=2
    count+=expect_rejection(parse,name,data)
    data=obj(b)
    data['data']['columns'][1]['name']='symbol'
    count+=expect_rejection(parse,name,data)
    return count
def main():
    runtime()
    rec,data=audit_keys()
    print(rec['state'],rec['total_study_attempts'],rec['price_coverage'],rec['accepted_splits'],rec['accepted_dividends'])
    if sys.argv[1:]==['final']:
        check(rec['state']in ('all responses','stopped'),'still collecting')
        rec['bad_rows_rejected']=sum(mutate(k) for k,c in rec['calls'].items() if c['accepted']and k in ('anchor','splits','dividends'))
        print(write_or_check('DiscreteSource.json',encode(rec)))
    else:check(len(sys.argv)==1,'argument')
if __name__=='__main__':main()
