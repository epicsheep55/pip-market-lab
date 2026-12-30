"""Independent minimization and ambiguous-packet tests for the final inert snapshot."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE=Path(__file__).resolve().parent
PIN='f10f79abe6dd4d560cb62df0e69b803f7cd4df406f3c5eaf7ebd0f006a9b5f03'


def need(q):
    if not q: raise ValueError("unexpected retained fields or control flow")


def proof():
    raw=(HERE/'Candidate.txt').read_bytes()
    need(sha256(raw).hexdigest()==PIN)
    tree=ast.parse(raw)
    base=HERE/'projection.py'
    need(sha256(base.read_bytes()).hexdigest()=='09d4d47198beeb07097de4630b563845622a6131ffaae164f67ab513225b69b3')
    ns=runpy.run_path(str(base))['selected'](tree)
    seen=[]
    def reject(label,f,*args):
        try: f(*args)
        except (ValueError,RuntimeError):
            seen.append(label)
        else: raise ValueError("a malformed packet was retained")
    canary='INVENTED-DISCARDED-TEXT'
    ts='2026-12-30T15:00:00Z'
    q={'bp':9,'ap':10,'bs':4,'as':4,'t':ts,'c':['R'],'ax':'V','bx':'V'}
    item={'id':10,'symbols':['TEST','OTHER'],'source':'SOURCE','created_at':ts,'updated_at':ts}
    Q,N=ns['quote_fields'],ns['news_fields']
    def quotes(x): return Q({'quotes':{'TEST':x}},('TEST',))
    def news(x): return N({'news':[x],'next_page_token':canary})
    a=quotes(dict(q,extra=canary))
    b=news(dict(item,headline=canary,content=canary,body=canary,summary=canary,
                author=canary,url=canary,images=[canary],unrecognized=canary))
    need(a=={'quotes':{'TEST':q}} and b=={'news':[item],'more':True})
    need(canary not in json.dumps([a,b,ns['public_error']({'message':canary,'code':canary})]))
    for key in ('error','errors','code','message'):
        reject('quote_'+key,quotes,dict(q,**{key:canary}))
        reject('news_'+key,news,dict(item,**{key:canary}))
    reject('extra_quote_symbol',Q,{'quotes':{'OTHER':q}},('TEST',))
    for k,value in {'feed':'sip','currency':'CAD','venue':'OTHER','country':'CA'}.items():
        reject('page_'+k,Q,{'quotes':{'TEST':q},k:value},('TEST',))
    # Only in-memory synthetic callback. No reader module, startup, transport or connection.
    nodes=[f for f in tree.body if isinstance(f,ast.FunctionDef) and f.name in ('market','read')]
    need(len(nodes)==2 and all(not n.decorator_list for n in nodes))
    allowed={'isinstance':isinstance,'set':set,'dict':dict,'RuntimeError':RuntimeError,'ValueError':ValueError}
    env={'__builtins__':allowed,'public_error':ns['public_error'],'NAME':'DUMMY',
         'ALLOWED':{'get_clock'}}
    for f in nodes:
        for n in ast.walk(f):
            if isinstance(n,ast.Call):
                need(ast.unparse(n.func) in ('call','market','public_error','set','RuntimeError','decode','ValueError','isinstance')
                     or (isinstance(n.func,ast.Attribute) and n.func.attr in ('join','get','intersection')))
    exec(compile(ast.Module(nodes,[]),'<synthetic envelope only>','exec'),env)
    def packet(d):
        def local(method,params):
            need(method=='mcpServer/tool/call' and params['server']=='DUMMY' and params['tool']=='get_clock')
            return d
        return env['read'](local,'TEST',{'get_clock':{'inputSchema':{}}},'get_clock',{})
    clock={'timestamp':ts,'is_open':True}
    clean={'_alpaca_mcp_security':{'tool_name':'get_clock'},'data':clock}
    need(packet({'structuredContent':clean})==clock)
    for key in ('error','errors','code','message'):
        reject('outer_'+key,packet,{'structuredContent':clean,key:canary})
        reject('envelope_'+key,packet,{'structuredContent':dict(clean,**{key:canary})})
        reject('payload_'+key,packet,{'structuredContent':dict(clean,data=dict(clock,**{key:canary}))})
    need(len(seen)==len(set(seen))==25)
    # Preserve separate evidence of what downstream validation must still exclude.
    need(quotes(dict(q,currency='CAD',feed='sip',symbol='OTHER'))['quotes']['TEST']['currency']=='CAD')
    need(news(dict(item,symbols=['OTHER']))['news'][0]['symbols']==['OTHER'])
    need(quotes(None)=={'quotes':{'TEST':{}}} and news(None)['news']==[{}])
    return dict(sha256=PIN,rejections=seen,quoted_symbol_roster_checked=True,
                projection_dropped_unrecognized_text=True,raw_news_content_or_cursor=False,
                contradictory_row_requires_screen=True,unrelated_news_symbol_retained=True,
                malformed_rows_held_as_empty=True,external_requests=0,account_permissions_verified=False)
