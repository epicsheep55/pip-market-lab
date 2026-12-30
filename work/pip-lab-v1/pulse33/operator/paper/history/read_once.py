"""Compare aged quotes in twenty fixed full sessions. No model, order or account calls."""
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
    days=json.loads((HERE/'Calendar.json').read_bytes())['sessions']
    full=[k['date']for k in days if k['open']=='09:30' and k['close']=='16:00']
    expected=['2026-11-30']+['2026-12-%02d'%k for k in (1,2,3,4,7,8,9,10,11,14,15,16,17,18,21,22,23,28,29)]
    require(full==expected,'Full days changed')
    return full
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
def quote(m,call,tid,tools,day,slot):
    require(slot in ('entry','exit') and day in roster() and QUOTE in tools,'Unexpected query')
    sym='AAPL'
    feed='sip'
    base=day+('T17:38:' if slot=='entry' else 'T17:53:')
    args=dict(symbols=sym,feed=feed,currency='USD',start=base+'05Z',end=base+'10Z',limit=2,sort='desc')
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
def main():
    source=BASE/'reader.py'
    require(pin(source)=='f10f79abe6dd4d560cb62df0e69b803f7cd4df406f3c5eaf7ebd0f006a9b5f03','Check reader version')
    m=runpy.run_path(str(source))
    dates=roster()
    require(sys.argv[1:]==['compare'] and m['stamp']().startswith('2026-12-30T17:'),'Window closed')
    with (HERE/'Started.txt').open('x',encoding='ascii')as f:f.write(m['stamp']())
    r=dict(research_only=True,orders=0,provider='Alpaca Trading Paper',symbol='AAPL',feed='sip',currency='USD',
           calendar=pin(HERE/'Calendar.json'),plan=pin(HERE/'Plan.md'),script=pin(Path(__file__)),slots=['entry','exit'],
           started=m['stamp'](),dates=dates,rows=[],requests=0)
    try:
        exe=m['check_config']()
        with m['connect'](exe) as call:
            tid,t=m['start'](call)
            for day in dates:
                for slot in r['slots']:
                    r['requests']+=1
                    value=quote(m,call,tid,t,day,slot)
                    r['rows'].append(dict(value,day=day,slot=slot,seen=m['stamp']()))
                    require(value['status']!='unrecognized','Unknown response')
    except Exception as e:r['unavailable']=type(e).__name__
    r['ended']=m['stamp']()
    out=HERE/'History.json'
    with out.open('x',encoding='ascii',newline='\n') as f:json.dump(r,f,indent=2,allow_nan=False,sort_keys=True);f.write('\n')
    print(r['requests'],len(r['rows']),sum(x['status']=='present' for x in r['rows']),r.get('unavailable',''),pin(out))
if __name__=='__main__':main()
