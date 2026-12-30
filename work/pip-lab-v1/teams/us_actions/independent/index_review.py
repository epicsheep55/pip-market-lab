"""Offline check of the separate public index metadata enquiry."""
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from market_source import runtime,check,safe,digest,obj,encode,write_or_check,audit,iso,REV,finish,urlsplit,parse_qsl,PREFIX
from snapshot_review import expect_rejection
P=HERE.parent/'investigation'
PINS={
  'Scope.md':'f86d060d423ff7c94bda8a53720032937fc5705c1932d3dc95b43a1c76154786',
  'indexes.py':'9ea187ab154481b395e751d8b4efa9ee013b537ea3f2a1c32361bd2580f02852',
  'metadata/indexes.start':'b2f36686c8b5b2d5c7694045bb0bfca9be516f40b71f1d8347a14b6c915b8333',
  'metadata/indexes.record':'dccd78436e6912bd25fbeb308e78822ea9a69b6d24ebc7fff152b7fde0c479e1',
  'metadata/indexes.json':'73863ae6ed37c6f591af9d4925b4bea868a53f62252492593a837cf5105a29fd'}
STATEMENT=("SELECT DOLT_HASHOF('master') AS revision, TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX, COLUMN_NAME "
           "FROM information_schema.statistics WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN "
           "('ohlcv','split','dividend','symbol') ORDER BY TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX")
def source(a,b,prior):
    check(a['code']is a['error']is None and a['approved']is False and a['host']=='www.dolthub.com','origin')
    parts=urlsplit(a['path'])
    check(not(parts.scheme or parts.fragment or parts.netloc) and parts.path==PREFIX+'sql','route')
    check(parse_qsl(parts.query,keep_blank_values=True,strict_parsing=True)==[('ref','master'),('q',STATEMENT)],'query')
    check(a['start']>=prior+3000 and finish('indexes',a,b),'status')
    check(b['status']=='success'and not b['categories'],'query acceptance')
def metadata(payload):
    check(set(payload)=={'data'} and set(payload['data'])=={'rows','columns','status'},'envelope')
    x=payload['data']
    check([v['name'] for v in x['columns']]==['revision','TABLE_NAME','INDEX_NAME','SEQ_IN_INDEX','COLUMN_NAME'],'columns')
    check(x['status']=='success' and 0<len(x['rows'])<100,'response')
    fields={}
    for rev,table,name,num,column in x['rows']:
        cols=fields.setdefault(table,[])
        check(rev==REV and name=='PRIMARY' and num==str(1+len(cols)) and column not in cols,'index')
        cols.append(column)
    check(fields=={'dividend':['act_symbol','ex_date'],'ohlcv':['date','act_symbol'],'split':['act_symbol','ex_date'],'symbol':['act_symbol']},'order')
    return fields
def main():
    runtime()
    prior,rows=audit()
    check(not rows and prior['stopped'] and encode(prior)==safe(HERE/'MarketSource.json'),'prior failure')
    previous=obj(safe(HERE.parent/'longer/q2026.record'))
    stored={k:safe(P/k) for k in PINS}
    check({k:digest(b)for k,b in stored.items()}==PINS,'pins')
    check({p.name for p in (P/'metadata').iterdir()}=={'indexes.start','indexes.record','indexes.json'},'one metadata call')
    a,b=(obj(stored['metadata/indexes.'+s])for s in ('start','record'))
    raw=stored['metadata/indexes.json']
    source(a,b,previous['end'])
    check(digest(raw)==b['sha256'] and len(raw)==b['nbytes'],'binding')
    payload=obj(raw)
    fields=metadata(payload)
    schema=obj(safe(HERE.parent/'longer/schema.json'))['data']['rows']
    check(all(any(r[0]==REV and r[1:3]==[table,key]for r in schema) for table,cols in fields.items() for key in cols),'column membership')
    old=parse_qsl(urlsplit(previous['path']).query,keep_blank_values=True,strict_parsing=True)[1][1]
    check('FROM ohlcv' in old and old.split('ORDER BY ')[1].replace(chr(96),'').split(', ')==fields['ohlcv'],'order')
    wrong=0
    for k,v in [('host','example.invalid'),('path',previous['path']),('start',previous['end'])]:
        wrong+=expect_rejection(source,{**a,k:v},b,previous['end'])
    for k,v in [('restriction',True),('categories',['denied']),('status','timeout')]:
        wrong+=expect_rejection(source,a,{**b,k:v},previous['end'])
    for i,v in enumerate(['y'*32,'other','unknown','8','close']):
        changed=obj(raw)
        changed['data']['rows'][2][i]=v
        wrong+=expect_rejection(metadata,changed)
    total=prior['bytes_recorded']+len(raw)
    check(total==39957 and prior['attempts']==7,'study total')
    proof={'start':iso(a['start']),'finish':iso(b['end']),'gap_ms':a['start']-previous['end'],
           'duration_ms':b['end']-a['start'],'revision':REV,'pins':PINS,
           'script':digest(safe(Path(__file__))),'earlier':digest(safe(HERE/'MarketSource.json')),
           'schema_matches':True,'ohlcv_order_matches_prior_sort':True,'cause_determined':False,
           'index_columns':fields,'metadata_fields':len(payload['data']['rows']),
           'market_rows':0,'attempts_through_metadata':8,'bytes_through_metadata':total,
           'mutations_rejected':wrong}
    print(write_or_check('IndexReview.json',encode(proof)))
if __name__=='__main__':main()
