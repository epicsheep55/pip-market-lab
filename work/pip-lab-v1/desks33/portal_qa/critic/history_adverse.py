"""History and local skip regression probes. Operates only on in-memory strings."""
from pathlib import Path
from hashlib import sha256
from runpy import run_path
import json
import re

HERE=Path(__file__).resolve().parent
BEFORE=HERE/'history_before'
C=run_path(str(HERE/'verify.py'))
need=C['need']


def replaced(text,old,new):
    need(text.count(old)==1,'fixture no longer uniquely targets reviewed code')
    return text.replace(old,new,1)


def run(folder=C['DEFAULT']):
    receipt=json.loads((BEFORE/'Refusal.json').read_text('ascii'))
    original=BEFORE/'verify_before.py'
    old_js=(BEFORE/'main_script.txt').read_text('utf8')
    need(sha256(original.read_bytes()).hexdigest()==receipt['checker_sha256'] and
         sha256(old_js.encode()).hexdigest()==receipt['script_sha256'],'initial evidence drift')
    try:
        run_path(str(original))['program'](old_js)
    except ValueError as e:
        need(receipt['observed_error']=='Pip failed safety check, '+str(e),'different initial refusal')
    else:
        raise AssertionError('lost initial rejection')

    raw=(Path(folder)/'Pip.html').read_bytes()
    html=raw.decode('utf8').replace('\r\n','\n')
    C['check']('Pip',html)
    page=C['Page']()
    page.feed(html)
    page.close()
    js=page.js[0]
    need(js.count('window.history')==js.count('window.navigation?.currentEntry?.key')==
         js.count('browser.state?.pipVisit')==js.count("browser.replaceState({pipVisit:visitKey},'')")==1,
         'unexpected history read or write')
    need("String(window.performance.timeOrigin)+'-'+(++visitNumber)" in js and
         'visits.size>80' in js and "if(h==='#main'" not in js,'unexpected token or shortcut')
    need("e.button===0&&!e.ctrlKey&&!e.shiftKey&&!e.altKey&&!e.metaKey" in js,'skip activation')

    def rehash(edited):
        # A matching replacement CSP cannot by itself prove the script acceptable.
        text=replaced(replaced(html,js,edited),C['hash64'](js),C['hash64'](edited))
        parsed=C['Page']()
        parsed.feed(text)
        parsed.close()
        C['policy'](parsed.meta['content-security-policy'],parsed.js,parsed.styles,'Pip')
        return text

    counts={}
    def reject(label,edited):
        text=rehash(edited)
        try:
            C['check']('Pip',text)
        except ValueError:
            counts[label]=counts.get(label,0)+1
        else:
            raise AssertionError('accepted changed '+label+' fixture '+str(counts.get(label,0)))

    C['check']('Pip',rehash(js+'\n'))
    reject('previous',old_js)
    for old,new in [
        ("{pipVisit:visitKey},''","{pipVisit:visitKey},'','https://example.invalid/'"),
        ("{pipVisit:visitKey},''","{pipVisit:visitKey},'','#saved'"),
        ('pipVisit:visitKey','pipVisit:visitKey,filters:obj'),
        ('pipVisit:visitKey','pipVisit:goalState.target'),
        ('pipVisit:visitKey','pipVisit:obj.newsText'),
        ('pipVisit:visitKey','pipVisit:location.hash'),
        ('pipVisit:visitKey','pipVisit:move'),
        ('browser.replaceState','browser.pushState'),
        ('nativeKey||browser.state?.pipVisit','browser.state'),
        ('window.performance.timeOrigin','goalState.principal'),
        ('visits.size>80','visits.size>800'),
        ('window.navigation?.currentEntry?.key','window.navigation?.currentEntry?.url'),
        ('const h=location.hash',"const h=location.hash\n    if(h==='#main'&&viewHash!==null)return"),
    ]:
        reject('within_visit',replaced(js,old,new))
    for addition in [
        'const h=history', 'const alt=window.history', 'const n=navigation', 'const t=window',
        'const p=window.navigation', 'const {history:h}=window', 'const x=globalThis',
        'const h=window["history"]', 'const a=window?.history', 'const w=self',
        'const root=parent', 'const alias=this', "const alias=document.defaultView",
        'const key=browser.state', 'const secret=visitKey', 'const extra=visits',
        'const {state}=browser', 'const data2=window.performance.timeOrigin',
        "window.history.pushState({},'','#extra')", "location.replace('https://example.invalid/')",
        "navigation.navigate('https://example.invalid/')", "window.open('https://example.invalid/')",
        'Map.prototype.set=()=>{}', "Object.assign=()=>{}", 'visit()',
    ]:
        reject('outside_visit',js+'\n'+addition+'\n')
    for old,new in [
        ('e.button===0','e.button===1'),('e.preventDefault()\n        $(\'#main\')',"$('#main')"),
        ('!e.shiftKey','true'),('!e.ctrlKey','true'),('!e.altKey','true'),('!e.metaKey','true'),
        ("e.target.closest('.skip')","e.target.closest('a')"),
        ("window.scrollTo(0,0)\n        return","window.scrollTo(0,8)\n        return"),
    ]:
        reject('skip',replaced(js,old,new))
    return {'page_sha256':sha256(raw).hexdigest(),'original_refusal_reproduced':True,
            'matching_csp_rejections':counts,'total':sum(counts.values())}


if __name__=='__main__':
    print(run())
