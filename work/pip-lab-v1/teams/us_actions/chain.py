"""Local public request audit for PIP-238, independent of any result. No network calls."""
import sys, json, datetime as dt, urllib.parse
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import archive as A
from longer import HOST,ROOT,get,sha,unpack,require,MAX_SIZE
from ledger import output
def instant(value):
    return dt.datetime.fromtimestamp(value/1000,dt.timezone.utc).isoformat(timespec='milliseconds')
def trace():
    A.guard()
    events=[]
    total=0
    held={}
    for marker in A.HOME.glob('*/*.start'):
        rec=marker.with_suffix('.record')
        start=unpack(get(marker))
        o=unpack(get(rec))
        require(start['host']==o['host']==HOST and start['path']==o['path'] and start['start']==o['start']<=o['end'],'request')
        total+=o['nbytes']
        require(0<=o['nbytes']<=MAX_SIZE+1 and total<50000000,'bytes')
        key=rec.relative_to(A.HOME).as_posix()
        body=marker.with_suffix('.json')
        require(bool(o['approved'])==body.exists(),'approved body')
        if o['approved']:
            require(o['code']==200 and len(get(body))==o['nbytes'] and sha(get(body))==o['sha256'],'approved digest')
        if marker.parent==A.RAW and marker.stem in A.QUERIES:
            name=marker.stem
            path=ROOT+'/sql?'+urllib.parse.urlencode({'ref':'master','q':A.QUERIES[name]},quote_via=urllib.parse.quote)
            require(path==o['path'],'target')
            if o['approved']:
                data=unpack(get(body))['data']
                require(data['status']=='success' and not data.get('warnings') and len(data['rows'])<1000,'response')
                require(all(r[0]==A.HEAD for r in data['rows']),'revision')
                held[name]=data
        events.append(dict(request=key,start=instant(o['start']),end=instant(o['end']),http=o['code'],approved=o['approved'],
                           error=o.get('error'),nbytes=o['nbytes'],receipt_sha256=sha(get(rec)),start_sha256=sha(get(marker)),
                           body_sha256=o['sha256']))
    events.sort(key=lambda e:e['start'])
    require([r['request'] for r in events[:6]]==['public/branches.record','public/documents.record','required_fields/license.record',
                                             'branch_format/license.record','longer/license.record','longer/schema.record'],'previous receipts')
    require(len(events)<=21 and [r['request']for r in events[6:]]==[f'longer/{key}.record' for key in list(A.QUERIES)[:len(events)-6]],'order')
    require(all(r['approved'] for r in events[4:-1]),'stop after failure')
    for i,j in zip(events[5:],events[6:]):
        require((dt.datetime.fromisoformat(j['start'])-dt.datetime.fromisoformat(i['end'])).total_seconds()>=3,'pace')
    return held,dict(revision=A.HEAD,calls=len(events),received_bytes=total,failed_calls=sum(not r['approved'] for r in events),
                     received_rows={n:len(v['rows'])for n,v in held.items()},records=events)
if __name__=='__main__':
    saved,logs=trace()
    require(len(logs['records'])==21 or not logs['records'][-1]['approved'],'in progress')
    print(output(A.HOME/'Chain.json',(json.dumps(logs,indent=2,sort_keys=True)+'\n').encode()))
    print(logs['calls'],logs['received_bytes'],logs['received_rows'])
