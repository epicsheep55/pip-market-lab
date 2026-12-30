"""Offline audit of the DoltHub collection. No requests and no collector imports."""
from pathlib import Path
from datetime import date
import sys, json, re
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from sessions import encode,write_or_check,check
from receipts import unique,iso,parse_qsl,urlsplit,REV,digest,PREFIX,verify,PINS as ORIG
from licensestop import diagnosis,CERT
from branchstop import status,PINS as TIMEOUT
from permission import identify,KEY as LICENSE
PUB=ROOT.parent/'longer'
PINS={
 'MarketReviewPlan.md':'efbebc186236a2971d31d8d80297a0e904c39fac7519089b3e511d9ef490b488',
 'Method.json':'8852e4bb7065fcd1cb041c017762d28d2cfbc7e5d114e36c2749822e4ad6f2e3',
 'Compared.json':'935531eae9b4ddf14ea83a896806600dc1853cfe98a93f4720892e4aa4743394',
 'LicenseCheck.json':'338874842fa58712dd3db97e2d099b1c424cbef2689862953ba46994b935ce2e',
 '../longer/schema.json':'0161f682bef22cea367e1fd54d848aebca938047793759079bbb8387e18dea65',
 '../longer/schema.record':'6ed33b1c36ecd4e5a8cac6ad0328ff3cb01aa31f5ece260c2d23d2bbdfe7a65d',
 '../longer/schema.start':'3b4c1bce6edd4cdbf6f140cc4633e7a8057dc1b566550e3316e781be98b642ae',
 '../longer.py':'2421a3e1422e0e9ca02a91ede93d50d0e46712cc5fc04538b65c4496e3ede514',
 '../schema.py':'2084340150656ae7c1dbf817ae23f3db358e228bdc4f3815022d7d9f69c14533',
 '../archive.py':'8dea9d0abb38163447235fd8c587bc03614397b4a06dabd7bb27ab2155c728e6',
 '../Collection.md':'3400b4a9ba6bb3a75c316b8d3379b53628f4a6f5187dd5818dc20f03b76dc0f0',
}
EXPECTED=['license','schema','q2026','split','dividend']+['q'+str(x)for x in range(2025,2013,-1)]
def runtime():
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,'runtime')
def safe(path):
    check(path.resolve()==path and path.is_file() and path.stat().st_size<=1_250_001,'unsafe file')
    return path.read_bytes()
def reject(_):
    raise ValueError('invalid numeric token')
def obj(b):
    return json.loads(b.decode('utf-8'),object_pairs_hook=unique,parse_constant=reject)
def original():
    def get(k):
        p=(ROOT/k).resolve()
        check(p.is_relative_to(ROOT.parent),'pin path')
        return safe(p)
    for k,h in PINS.items():check(digest(get(k))==h,k)
    for k,h in obj(get('Method.json'))['pins'].items():check(digest(get(k))==h,k)
    for k,h in obj(get('Compared.json'))['pins'].items():check(digest(get(k))==h,k)
    for k,h in obj(get('LicenseCheck.json'))['pins'].items():check(digest(get('../longer/'+k))==h,k)
    datasets=[]
    for folder,pins in [('public',ORIG),('required_fields',CERT),('branch_format',TIMEOUT)]:
        body={p.name:safe(p) for p in (ROOT.parent/folder).iterdir()}
        check({n:digest(b)for n,b in body.items()}==pins,'early '+folder)
        datasets.append(body)
    verify(datasets[0])
    rec=[obj(datasets[0][x+'.record']) for x in ('branches','documents')]
    for data,checker in zip(datasets[1:],(diagnosis,status),strict=True):
        first=obj(data['license.start'])
        last=obj(data['license.record'])
        checker(first,last,rec[-1]['end'])
        rec.append(last)
    return rec
def query(k):
    pre="SELECT DOLT_HASHOF('master') AS revision, "
    if k=='license':return pre+"doc_name, doc_text FROM dolt_docs"
    if k=='schema':return pre+"TABLE_NAME, COLUMN_NAME, DATA_TYPE, ORDINAL_POSITION FROM information_schema.columns WHERE TABLE_SCHEMA=DATABASE() ORDER BY TABLE_NAME, ORDINAL_POSITION"
    universe="act_symbol IN ('SPY','NVDA','GOOGL')"
    if k in ('dividend','split'):
        cols='amount'if k=='dividend'else 'to_factor, for_factor'
        return pre+f"act_symbol, ex_date, {cols} FROM \x60{k}\x60 WHERE {universe} AND ex_date BETWEEN '2014-01-01' AND '2026-12-28' ORDER BY ex_date, act_symbol"
    check(k in EXPECTED and k[0]=='q','year')
    y=k[1:]
    stop='12-28' if y=='2026'else '12-31'
    return pre+f"act_symbol, \x60date\x60, \x60close\x60 FROM ohlcv WHERE {universe} AND \x60date\x60 BETWEEN '{y}-01-01' AND '{y}-{stop}' ORDER BY \x60date\x60, act_symbol"
def start(k,a,prior):
    check(set(a)=={'start','code','approved','error','host','path'},'start fields')
    check(a['code']is a['error']is None and a['approved']is False,'start')
    check(a['host']=='www.dolthub.com','origin')
    check(type(a['start']) is int and a['start']-prior>=3000,'clock')
    url=urlsplit(a['path'])
    check(not(url.netloc or url.fragment or url.scheme) and url.path==PREFIX+'sql','route')
    check(parse_qsl(url.query,keep_blank_values=True,strict_parsing=True)==[('ref','master'),('q',query(k))],'query '+k)
def finish(k,a,b):
    check(all(a[x]==b[x]for x in ('path','host','start')),'request mismatch')
    check(type(b['end'])is int and b['end']>=b['start'],'end')
    check(type(b['nbytes'])is int and 0<=b['nbytes']<=1250001,'bytes')
    check(re.fullmatch('[a-f0-9]{64}',b['sha256']) is not None,'digest')
    if b['approved'] is False:
        check(b['error'] is not None,'failure')
        return False
    check(b['approved'] is True and b['code']==200 and b['restriction'] is False and b['error'] is None and b['response_type']=='application/json','response')
    check(0<b['nbytes']<=1_250_000,'response size')
    return True
def response(k,b,raw):
    check(len(raw)==b['nbytes'] and digest(raw)==b['sha256'],'body')
    data=obj(raw)
    check(set(data)=={'data'},'outer')
    data=data['data']
    check(set(data)=={'status','columns','rows'} and data['status']=='success','success')
    rows=data['rows']
    cols=[x['name']for x in data['columns']]
    expected={'license':['doc_name','doc_text'],'schema':['TABLE_NAME','COLUMN_NAME','DATA_TYPE','ORDINAL_POSITION'],
              'split':['act_symbol','ex_date','to_factor','for_factor'],'dividend':['act_symbol','ex_date','amount']}
    check(cols==['revision']+expected.get(k,['act_symbol','date','close']),'column order')
    check(isinstance(rows,list) and len(rows)<1000,'limit')
    check(all(type(row)is list and len(row)==len(cols) and row[0]==REV and all(type(v)is str for v in row) for row in rows),'revision or data type')
    if k=='license':
        check(identify(data)==obj(safe(ROOT/'LicenseCheck.json'))['license_utf8_sha256'],'license')
    if k=='schema':
        shape={'ohlcv':{'act_symbol':'varchar','date':'date','close':'decimal'},'split':{'act_symbol':'varchar','ex_date':'date','to_factor':'decimal','for_factor':'decimal'},'dividend':{'act_symbol':'varchar','ex_date':'date','amount':'decimal'}}
        for table,items in shape.items():
            found={r[2]:r[3]for r in rows if r[1]==table}
            check(items.items()<=found.items() if table=='ohlcv'else items==found,'schema '+table)
    return [r[1:]for r in rows]
def audit():
    early=original()
    previous=early[-1]['end']
    receipt={'source':'post-no-preference/stocks','revision':REV,'terms':'CC BY-SA 4.0','pinned':PINS,
        'source_check':digest(safe(Path(__file__))),
        'before_longer':[dict(start=iso(x['start']),finish=iso(x['end']),http=x['code'],error=x['error'],nbytes=x['nbytes']) for x in early],
        'records':{},'files':{},'no_independent_network_calls':True}
    files={p.name:safe(p)for p in PUB.iterdir()}
    receipt['files']={k:digest(v)for k,v in files.items()}
    nbytes=sum(x['nbytes']for x in early)
    collected={}
    stopped=False
    for k in EXPECTED:
        if k+'.start' not in files:break
        a=obj(files.pop(k+'.start'))
        start(k,a,previous)
        detail={'start':iso(a['start']),'spacing_ms':a['start']-previous,'claimed_only':True}
        receipt['records'][k]=detail
        if k+'.record' not in files:break
        b=obj(files.pop(k+'.record'))
        good=finish(k,a,b)
        detail.update(claimed_only=False,finish=iso(b['end']),http=b['code'],error=b['error'],bytes=b['nbytes'],accepted=good)
        nbytes+=b['nbytes']
        previous=b['end']
        if not good:
            stopped=True
            break
        values=response(k,b,files.pop(k+'.json'))
        detail.update(rows=len(values),row_revision_observed=bool(values))
        if k not in ('license','schema'):collected[k]=values
    check(not files,'extra or nonsequential attempts')
    receipt.update(attempts=4+len(receipt['records']),bytes_recorded=nbytes,all_calls_closed=all(not r['claimed_only']for r in receipt['records'].values()),
        planned_attempts=4+len(EXPECTED),stopped=stopped,remaining=[x for x in EXPECTED if x not in receipt['records']])
    check(receipt['attempts']<=21 and nbytes<50_000_000,'study bounds')
    return receipt,collected
if __name__=='__main__':
    runtime()
    receipt,data=audit()
    print(receipt['attempts'],receipt['bytes_recorded'],receipt['stopped'],receipt['all_calls_closed'],{k:len(v) for k,v in data.items()})
    if sys.argv[1:]==['final']:
        check(receipt['all_calls_closed'] and (receipt['stopped'] or not receipt['remaining']),'in progress')
        print(write_or_check('MarketSource.json',encode(receipt)))
