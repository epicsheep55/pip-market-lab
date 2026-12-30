"""Read-only source audit for supplied Pulse bytes, with no browser or file discovery."""
from collections import Counter
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from runpy import run_path
import re


BASE=run_path(str(Path(__file__).resolve().parents[2]/'critic/pulse.py'))
ROUTES=('overview','prices','news','simulations','teams')
SIBLINGS={'Pip.html','Stocks.html','Holdings.html','Participation.html'}
PIP_TABS={'overview','stocks','stocks/after','stocks/costs','news','crypto','property',
          'property/solar','income','lab','teams'}
VOID={'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}


def need(ok, why):
    if not ok:
        raise ValueError(why)


class Controls(HTMLParser):
    """Collect names and link evidence independently of the earlier CSP parser."""
    def __init__(self):
        super().__init__()
        self.stack=[]
        self.targets={}
        self.labels={}
        self.actions=[]
        self.scripts=[]

    def handle_starttag(self,tag,pairs):
        a=dict(pairs)
        hidden=(tag in {'noscript','script','style'} or 'hidden' in a or 'inert' in a or
                a.get('aria-hidden')=='true' or bool(self.stack and self.stack[-1]['hidden']))
        node=dict(tag=tag,a=a,text=[],hidden=hidden)
        if 'id' in a:
            self.targets[a['id']]=node
        if tag=='label' and a.get('for'):
            self.labels[a['for']]=node
        if tag=='script' and a.get('type')!='application/json':
            self.scripts.append(node)
        if tag in ('a','input','select','textarea','button'):
            node['label']=next((x for x in reversed(self.stack) if x['tag']=='label'),None)
            self.actions.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_endtag(self,tag):
        for i in range(len(self.stack)-1,-1,-1):
            if self.stack[i]['tag']==tag:
                del self.stack[i:]
                return

    def handle_data(self,text):
        if self.stack and self.stack[-1]['tag'] in ('style','script'):
            self.stack[-1]['text'].append(text)
            return
        if self.stack and not self.stack[-1]['hidden']:
            for el in self.stack:
                if el['tag'] in ('a','button','label') or 'id' in el['a']:
                    el['text'].append(text)

    def named(self,node):
        a=node['a']
        if (a.get('aria-label') or '').strip():
            return True
        ids=(a.get('aria-labelledby') or '').split()
        if ids and all(key in self.targets and ''.join(self.targets[key]['text']).strip() for key in ids):
            return True
        if node['tag'] in ('a','button') and ''.join(node['text']).strip():
            return True
        label=node['label'] or self.labels.get(a.get('id'))
        return bool(label and ''.join(label['text']).strip())


def source(js):
    # Unlike a normal page hash check these also apply to a rehashed mutation.
    deny=[
        (r'\b(?:BroadcastChannel|MessageChannel|SharedWorker|WebTransport|WebSocket|FileReader|'
         r'FormData|sendBeacon|navigator|postMessage|cookieStore|caches|CacheStorage|WebAssembly|'
         r'URLSearchParams|credentials|clipboard|localStorage|sessionStorage|indexedDB|'
         r'globalThis|eval|atob|importScripts|serviceWorker|Worker|RTCPeerConnection)\b',
         'communication or persistence API'),
        (r'\b(?:window|document|self|parent|top|frames|location|history)\s*(?:\?\.|\[)|'
         r'\b(?:window|self|document)\s*\.\s*(?:name|cookie|referrer|defaultView|opener|parent|'
         r'history|navigation|frames|location(?!\.hash\b)|top)\b|\b(?:history|navigation)\s*\.\s*\w+|'
         r'\b(?:pushState|replaceState|updateCurrentEntry|traverseTo|requestSubmit|postMessage)\s*\(',
         'navigation or cross-window state'),
        (r'\b(?:location|documentURI|referrer)\b(?!\.hash\b)|'
         r'\b(?:hash|location|src|href|action|ping|target|srcdoc)\s*(?:\+?=)(?!=)|'
         r'\b(?:open|submit|click|dispatchEvent|requestSubmit|showOpenFilePicker|send)\s*\(|'
         r'\b(?:innerHTML|outerHTML)\s*\+?=\s*(?!["\x27\x60])\w+\.value\b|'
         r'\b(?:setAttribute|setAttributeNS)\s*\(\s*["\x27](?:target|href|formaction|ping|src|style)\b',
         'automatic navigation or input forwarding'),
        (r'=\s*(?:window|document|self|location|history|navigation|parent)\s*(?:;|\n|$)|'
         r'\b(?:window|self|document)\.(?:constructor|__proto__)\b|'
         r'\b(?:window|document)\s*\.\s*addEventListener\(\s*["\x27](?:message|storage|beforeunload)',
         'unexpected global or shared channel'),
    ]
    for pattern,why in deny:
        need(not re.search(pattern,js),why)


def run(raw: bytes):
    policy=BASE['run'](raw)
    doc=Controls()
    doc.feed(raw.decode('utf8'))
    doc.close()
    for script in doc.scripts:
        source(''.join(script['text']))
    need(len(doc.scripts)==policy['programs'],'disagreement on active scripts')
    counts=Counter()
    routes=Counter()
    returns=Counter()
    for node in doc.actions:
        a=node['a']
        tag=node['tag']
        if tag=='input':
            need((a.get('type') or 'text').lower() in
                 {'search','text','number','range','radio','checkbox','date','time','button'},
                 'unreviewed input type')
        if tag=='button':
            need(a.get('type','button')=='button','control submits or resets')
        need('form' not in a and 'formtarget' not in a and 'formmethod' not in a,'form association')
        if node['hidden'] or a.get('aria-disabled')=='true' or 'disabled' in a:
            continue
        if tag=='a':
            href=a['href']
            if href.startswith('#'):
                key=href[1:]
                need(key in doc.targets,'missing same-file target')
                if key in ROUTES:
                    need(a.get('tabindex','0')=='0' and doc.named(node),'unreachable route')
                    routes[key]+=1
            elif href.startswith('https://') or href.startswith('../'):
                counts['reference']+=1
            else:
                sibling,_,tab=href.removeprefix('./').partition('#')
                need(sibling in SIBLINGS,'unknown local report')
                if sibling=='Pip.html' and tab:
                    need(tab in PIP_TABS or re.fullmatch(r'(?:stocks|news)/(?:US|IL)/[A-Z0-9.-]+',tab),
                         'unknown Pip tab')
                need(a.get('tabindex','0')=='0' and doc.named(node),'unreachable return')
                returns[sibling]+=1
        else:
            need(doc.named(node),'control has no accessible label')
            counts[tag]+=1
    need(set(routes)==set(ROUTES),'missing section route')
    need(returns['Pip.html']>=1,'no explicit main report return')
    return {'sha256':sha256(raw).hexdigest(),'routes':dict(routes),'returns':dict(returns),
            'active_controls':dict(counts),'policy':policy}
