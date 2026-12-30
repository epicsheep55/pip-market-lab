"""Compare aged quotes in one fixed historic interval. No model, order or account calls."""
from pathlib import Path
from hashlib import sha256
import json,time,runpy,sys,datetime as dt
HERE=Path(__file__).resolve().parent
BASE=HERE.parent
QUOTE='get_stock_quotes'
PAPER='alpaca-trading-paper'
def require(ok,reason):
    if not ok:raise ValueError(reason)
def pin(f):return sha256(f.read_bytes()).hexdigest()
def roster():
    source=BASE/'contrast/Observed.json'
    require(pin(source)=='4d72ccbb037f244e431b2eb25215912d02d0c325a2619b05e6c8e0024b87b865','Frozen names changed')
    names=sorted(set(json.loads(source.read_bytes())['symbols'])-{'SPY','TEVA','VNQ'})
    require(len(names)==28 and all(1<len(k)<=6 and k.isascii()and k.isalpha()and k.isupper() for k in names),'Unexpected list')
    return names
def fields(m,raw,sym):
    if raw=={}:return []
    require(type(raw)is dict and set(raw)<={sym},'Unexpected quote symbols')
    quotes=raw.get(sym,[])
    require(isinstance(quotes,list) and len(quotes)<=2,'Unexpected row count')
    out=[]
    for q in quotes:
        require(type(q)is dict and not {'error','errors','message','code'}.intersection(q),'Missing quote fields')
        out.append(m['quote_fields']({'quotes':{sym:q}},[sym])['quotes'][sym])
    return out
def quote(m,call,tid,tools,sym,feed):
    require(feed in ('iex','sip') and sym in roster() and QUOTE in tools,'Unexpected query')
    args=dict(symbols=sym,feed=feed,currency='USD',start='2026-12-30T17:40:03Z',end='2026-12-30T17:40:08Z',limit=2,sort='desc')
    params=tools[QUOTE]['inputSchema']
    require(set(params['required'])<=set(args)<=set(params['properties']),'Unexpected schema')
    req={'threadId':tid,'server':PAPER,'tool':QUOTE,'arguments':args}
    resp=call('mcpServer/tool/call',req)
    require((resp.get('isError')is None or resp['isError']is False) and not {'error','errors','code','message'}.intersection(resp),'Provider error')
    if resp.get('structuredContent') is not None: body=resp['structuredContent']
    else:body=m['decode']('\n'.join(t.get('text','') for t in resp.get('content',[]) if t.get('type')=='text'))
    require(type(body)is dict and not {'error','errors','code','message'}.intersection(body) and body.get('_alpaca_mcp_security',{}).get('tool_name')==QUOTE,'Wrong tool response')
    b=body['data']
    require(type(b)is dict and not {'error','errors','code','message'}.intersection(b),'Provider error')
    require(b.get('feed',feed)==feed and b.get('currency','USD')=='USD','Wrong coverage')
    if 'quotes' not in b and b!={}:return {'status':'unrecognized','data':[]}
    rows=fields(m,b.get('quotes',{}),sym)
    return {'status':'present' if rows else 'missing','data':rows}
def sample():
    script=BASE/'reader.py'
    require(pin(script)=='f10f79abe6dd4d560cb62df0e69b803f7cd4df406f3c5eaf7ebd0f006a9b5f03','Reader changed')
    m=runpy.run_path(str(script))
    names=roster()
    report={'research_only':True,'orders':0,'symbols':names,'queries':0,'endpoint':'Alpaca Trading Paper',
            'source_sha256':pin(Path(__file__)),'plan_sha256':pin(HERE/'Plan.md'),'rows':[],'started':m['stamp'](),
            'start':'2026-12-30T17:40:03Z','end':'2026-12-30T17:40:08Z','coverage':'partial'}
    try:
        exe=m['check_config']()
        with m['connect'](exe) as call:
            tid,tools=m['start'](call)
            for sym in names:
                for feed in ('iex','sip'):
                    require(time.time()>dt.datetime(2026,12,30,17,56,tzinfo=dt.UTC).timestamp(),'Too recent')
                    report['queries']+=1
                    value=quote(m,call,tid,tools,sym,feed)
                    report['rows'].append(dict(value,symbol=sym,feed=feed,seen=m['stamp']()))
                    require(value['status']!='unrecognized','Unexpected results')
        report['coverage']='requested'
    except Exception as err:
        report['error']=type(err).__name__
    report['ended']=m['stamp']()
    return report
if __name__=='__main__':
    now=dt.datetime.now(dt.UTC).isoformat()
    require(sys.argv[1:]==['review'] and '2026-12-30T17:56:00'<=now<'2026-12-30T18:30:00','Outside this one study')
    with (HERE/'Started.txt').open('x',encoding='ascii')as f:f.write(now)
    r=sample()
    with (HERE/'Quotes.json').open('x',encoding='ascii',newline='\n') as f:
        json.dump(r,f,ensure_ascii=True,indent=2,sort_keys=True,allow_nan=False)
        f.write('\n')
    print(r['coverage'],r['queries'],len(r['rows']),r.get('error',''),pin(HERE/'Quotes.json'))
