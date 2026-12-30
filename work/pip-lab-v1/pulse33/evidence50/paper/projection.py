"""Replay only the pinned in-memory projection rules on invented objects."""
import ast
import builtins
from hashlib import sha256
import json
from pathlib import Path
import re

HERE=Path(__file__).resolve().parent
PINS={'ReaderSource.txt':'1641992b9feba24969b0fb47a9ead8459df0331c1d4a135b477827a2a15366f3',
      'Revision.txt':'652b1e2ed2d5af77223b71c67f73f3f91da59277d54cff4541e4760027bc96cf'}


def need(q):
    if not q: raise ValueError("independent projection check failed")


def selected(root):
    # Excludes capture, configuration, process, transport, and all startup code.
    names={'public_error','safeval','valid_text','must','news_fields','quote_fields'}
    nodes=[n for n in root.body if isinstance(n,ast.FunctionDef) and n.name in names]
    need(len(nodes)==len(names) and all(not n.decorator_list for n in nodes))
    allowed={'type','set','dict','list','int','str','float','abs','isinstance','len','all',
             'ValueError','any','bool'}
    safe={'get','items','append','lower','intersection','fullmatch'}
    for fn in nodes:
        for item in ast.walk(fn):
            need(not isinstance(item,(ast.Import,ast.ImportFrom,ast.Global,ast.Nonlocal)))
            if isinstance(item,ast.Attribute):
                need(item.attr in safe|{'ASCII'})
            if isinstance(item,ast.Call):
                need((isinstance(item.func,ast.Name) and item.func.id in names|allowed)
                     or (isinstance(item.func,ast.Attribute) and item.func.attr in safe))
    env={'__builtins__':{k:getattr(builtins,k) for k in allowed},'re':re}
    exec(compile(ast.Module(nodes,[]),'<pure projection fragments>','exec'),env)
    return env


def projection(filename):
    raw=(HERE/filename).read_bytes()
    need(sha256(raw).hexdigest()==PINS[filename])
    tree=ast.parse(raw)
    ns=selected(tree)
    original=filename=='ReaderSource.txt'
    canary='ILLUSTRATIVE-DO-NOT-RETAIN'
    now='2026-12-30T15:00:00Z'
    # Values in fields outside the retained schema must disappear.
    q={'bp':9,'ap':10,'bs':4,'as':4,'t':now,'c':['R'],'ax':'V','bx':'V',
       'unrequested_field':canary,'description':canary}
    quote=ns['quote_fields']({'quotes':{'TEST':q},'other':canary},('TEST',))
    expected={'bp':9,'ap':10,'bs':4,'as':4,'t':now,'c':['R'],'ax':'V','bx':'V'}
    need(quote=={'quotes':{'TEST':expected}})
    item={'id':10,'symbols':['TEST','OTHER'],'source':'SOURCE','created_at':now,'updated_at':now}
    news=ns['news_fields']({'news':[dict(item,headline=canary,body=canary,content=canary,
                   images=[canary],summary=canary,url=canary,author=canary)],'next_page_token':canary})
    need(news=={'news':[item],'more':True} and canary not in json.dumps([quote,news]))
    unrelated=ns['news_fields']({'news':[dict(item,symbols=['OTHER'])]})
    need(unrelated['news'][0]['symbols']==['OTHER'])
    try:
        ns['quote_fields']({'quotes':{'OTHER':q}},('TEST',))
    except ValueError: pass
    else: raise ValueError('unexpected symbol retained')
    try:
        ns['quote_fields']({'quotes':{'TEST':q},'currency':'CAD'},('TEST',))
    except ValueError: mismatch=False
    else: mismatch=True
    need(mismatch==original)
    # Check whether row-level bad data can disappear in a superficially valid projection.
    hidden=[]
    for flag in ('error','errors','code','message'):
        try:
            qt=ns['quote_fields']({'quotes':{'TEST':dict(q,**{flag:canary})}},('TEST',))
        except ValueError: pass
        else:
            if qt==quote: hidden.append('quote_'+flag)
        try:
            nt=ns['news_fields']({'news':[dict(item,**{flag:canary})],'next_page_token':'x'})
        except ValueError: pass
        else:
            if nt==news: hidden.append('news_'+flag)
    need(len(hidden)==8)
    # Syntactic validation allows short, unverified field values through.
    conflicts=ns['quote_fields']({'quotes':{'TEST':dict(q,symbol='OTHER',currency='CAD',feed='sip',
                                                       country='CA',venue='OTHER')}},('TEST',))
    need(conflicts['quotes']['TEST']['symbol']=='OTHER' and
         conflicts['quotes']['TEST']['currency']=='CAD')
    msg=ns['public_error']({'code':canary,'message':canary})
    need((canary in msg)==original)
    if not original:
        for bad in (True,403.0,-1,'401',{'detail':canary},[canary]):
            need(ns['public_error']({'code':bad})=='server request failed')
        need(ns['public_error']({'code':403})=='server request failed 403')
    # Inspect only AST shapes for CLI and mover fields. Never execute these functions.
    capture=next(f for f in tree.body if isinstance(f,ast.FunctionDef) and f.name=='capture')
    payload=next(n.value for n in ast.walk(capture) if isinstance(n,ast.Assign) and
                 isinstance(n.targets[0],ast.Name) and n.targets[0].id=='result')
    output={k.value for k in payload.keys}
    for n in ast.walk(capture):
        if isinstance(n,ast.Call) and ast.unparse(n.func)=='result.update':
            output.update(x.arg for x in n.keywords)
    need(output==set('mode research_only orders client_sha256 reader_sha256 plan_sha256 quote_rules_sha256 started symbols feed currency server is_open clock_utc clock_seen news_start news_seen news_page quote_start quote_seen quote_page in_window'.split()))
    movers=next(x for x in ast.walk(capture) if isinstance(x,ast.ListComp))
    need({k.value for k in movers.elt.keys}=={'symbol','price','percent_change'})
    need(all(ast.unparse(v.func) in ('valid_text','safeval') for v in movers.elt.values))
    guard=tree.body[-1]
    need(isinstance(guard,ast.If) and '__main__' in ast.unparse(guard.test))
    top_level_catch=any(isinstance(n,ast.ExceptHandler) and ast.unparse(n.type)=='Exception'
                        for n in ast.walk(guard))
    need(top_level_catch!=original)
    return dict(source_sha256=PINS[filename],quote_out_of_scope_rejected=True,
                projected_quote_fields=sorted(expected),news_keep=sorted(item),
                full_text_or_page_cursor_retained=False,unrelated_news_tag_retained=True,
                unvalidated_row_metadata_forwarded=True,top_level_CAD_accepted=mismatch,
                row_errors_erased=hidden,free_form_error_code_exposed=canary in msg,
                cli_exception_handler=top_level_catch,capture_keys_before_movers=sorted(output),
                check_only_mover_fields=['observed','last_updated','symbol','price','percent_change'])


def proof():
    return {k:projection(k) for k in PINS}
