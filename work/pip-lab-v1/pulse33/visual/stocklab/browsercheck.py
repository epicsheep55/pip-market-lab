"""Offline stock lab QA. Isolate each width, capture local evidence and report browser errors."""
from argparse import ArgumentParser
from datetime import datetime,timezone
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory,mkdtemp
from urllib.parse import urlsplit,unquote
import json,re

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
PUBLIC=HERE.parents[4]/'outputs/Pip-Pulse'
qa=run_path(str(HERE.parent/'roadmap/verify.py'))
digest,evaluate,click,screen,ready,settle=(qa[k]for k in ('digest','evaluate','click','screen','ready','settle'))
FIRST='b2d3dbae4cf736fd31b2550da99c74057075fc6061337712e8b1ef8b5f24eb4c'

def validate(raw):
    html=raw.decode('utf8')
    assert "default-src 'none'"in html and "connect-src 'none'"in html
    assert not re.search(r'<(?:form|iframe|img|link|base|object|embed|audio|video|frame)\b|<script\s|url\s*\(|@import|\son[a-z]+=|\s(?:src|action|ping|poster)=',html,re.I)
    assert not re.search(r'\b(?:fetch|XMLHttpRequest|WebSocket|EventSource|navigator|indexedDB|sessionStorage|localStorage|location|cookie|postMessage|sendBeacon|eval|Function|open\s*\(|import\s*\()',html)
    program,=re.findall('<script>(.*?)</script>',html,re.S)
    assert program.startswith('const model=')
    obj,end=json.JSONDecoder().raw_decode(program[len('const model='):])
    assert '<'not in program[:end+len('const model=')]
    links=re.findall('href="([^"]*)"',html)
    for url in links:
        ref=urlsplit(url)
        assert not any((ref.netloc,ref.scheme,ref.query))and not ref.path.startswith(('/','\\'))
        if ref.path:
            dest=(PUBLIC/unquote(ref.path)).resolve()
            assert dest.is_relative_to(PUBLIC.parent)or dest.is_relative_to(LAB)
            assert dest.is_file(),url
        else:assert f'id="{ref.fragment}"' in html,url
    return links

def preview(b,out,w):
    log={'width':w,'images':{}}
    assert evaluate(b,"return $('choice').options.length===8&&$('low').checked")
    for name,selector in [('top',''),('rows','#compare-rows'),('months','#months'),('intraday','#intraday')]:
        screen(b,out,log,name,selector)
    return log

def run(source,expected,check=preview):
    assert __debug__
    assert not str(source).startswith(('//','\\'))and '://'not in str(source)
    path=Path(source).resolve(strict=True)
    if path.is_dir():path=path/'StockLab.html'
    assert path.name=='StockLab.html'
    raw=path.read_bytes()
    sha=sha256(raw).hexdigest()
    assert sha==expected
    links=validate(raw)
    root=HERE/'runs'
    root.mkdir(exist_ok=True)
    out=Path(mkdtemp(dir=root,prefix=datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-')+sha[:8]+'-'))
    print(out.relative_to(HERE),flush=True)
    result={'sha256':sha,'links':links,'status':'incomplete','tests':[],'test':check.__name__}
    try:
        with TemporaryDirectory(dir=HERE,prefix='stock-')as tmp:
            page=Path(tmp)/'StockLab.html';page.write_bytes(raw)
            url=page.as_uri()
            for w in (390,1366):
                b=qa['browser'](str(page.parent/f'blank-{w}'))
                try:
                    b.start();b.allowed={url,url+'#intraday'}
                    b.call('Network.setBlockedURLs',urls=['http:*','https:*','ftp:*','ws:*','wss:*'])
                    b.viewport(w)
                    b.call('Page.navigate',url=url)
                    ready(b,url)
                    observed=check(b,out,w)
                    b.check()
                    assert not b.events['Page.windowOpen'] and not b.events['Network.loadingFailed']
                    assert not any(e['type']in ('assert','error')for e in b.events['Runtime.consoleAPICalled'])
                    observed.update(console_errors=0,external_requests=0)
                    result['tests'].append(observed)
                    print(w,'pass',flush=True)
                finally:b.close()
        assert path.read_bytes()==raw
        result['status']='passed'
    except Exception as e:
        result['error']=str(e)[:500]
        raise
    finally:(out/'Receipt.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    return out

def main(test=preview):
    cli=ArgumentParser()
    cli.add_argument('--source',default=HERE.parents[1]/'operator/later/first/StockLab.html')
    cli.add_argument('--expected',default=FIRST)
    args=cli.parse_args()
    run(args.source,args.expected,test)
if __name__=='__main__':main()
