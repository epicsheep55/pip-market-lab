"""Static CSP and resource check for an operator-supplied HTML byte string.

This module never reads a URL or executes a page. Source checks supplement CSP.
Actual browser behavior requires a separate, network-blocked preview.
"""
from base64 import b64encode
from collections import Counter
from hashlib import sha256
from html.parser import HTMLParser
from urllib.parse import urlsplit
import json
import re


def need(ok, why):
    if not ok:
        raise ValueError(why)


def token(text):
    return "'sha256-"+b64encode(sha256(text.encode('utf8')).digest()).decode('ascii')+"'"


def styles(text):
    css=re.sub(r'/\*.*?\*/','',text,flags=re.S)
    css=re.sub(r'url\(\s*["\x27]?#[a-z0-9_-]+["\x27]?\s*\)','',css,flags=re.I)
    need(not re.search(r'\\|//|@(?:import|font-face|namespace)|(?:url|image|image-set|src|expression)\s*\(',
                       css,re.I),'active style resource')


def program(js):
    # A matching hash authenticates a block only relative to the supplied policy.
    need(not re.search(r'\b(?:fetch|XMLHttpRequest|EventSource|WebSocket|WebTransport|RTCPeerConnection|'
                       r'navigator|Worker|SharedWorker|serviceWorker|postMessage|sendBeacon|localStorage|'
                       r'sessionStorage|cookie|indexedDB|globalThis|importScripts|eval|Function|'
                       r'createContextualFragment|insertAdjacentHTML|outerHTML|openDatabase)\b|'
                       r'\b(?:open|import|click|submit|requestSubmit|write|writeln|dispatchEvent)\s*\(|'
                       r'\bnew\s+(?:Image|Audio|Request)\b|\b(?:window|document|location|self)\s*\[|'
                       r'\b(?:location|href|src|action|srcdoc)\s*=(?!=)|\blocation\s*\.(?!hash\b)|'
                       r'\.hash\s*=(?!=)|\\(?:u\{?|x)[0-9a-fA-F]{2}',js),'unreviewed script API')
    need(not re.search(r'<\s*(?:base|script|object|form|link|iframe|embed|meta|img|image|source|video|audio)\b|'
                       r'\s(?:on\w+|ping|formaction|srcset|srcdoc|xlink:href)\s*=|'
                       r'\.setAttribute\s*\(\s*["\x27](?:href|src|ping|style|on\w+|action)\b|'
                       r'javascript\s*:',js,re.I),'unreviewed generated markup')


def policy(raw, scripts, sheets):
    rules={}
    for part in raw.split(';'):
        if not part.strip():
            continue
        name,*values=part.split()
        key=name.lower()
        need(key not in rules,'duplicate policy directive')
        rules[key]=values
    for key in ('default-src','base-uri','form-action'):
        need(rules.get(key)==["'none'"],'missing restrictive '+key)
    for key,values in rules.items():
        if key not in ('style-src','script-src'):
            need(values==["'none'"],'extra policy permission')
    for key,blocks in [('style-src',sheets),('script-src',scripts)]:
        actual=rules.get(key,rules['default-src'])
        expected=sorted(set(token(block) for block in blocks)) or ["'none'"]
        need(Counter(actual)==Counter(expected),'unmatched '+key+' grant')
    return sorted(rules)


def destination(href, fields):
    part=r'[A-Za-z0-9_][A-Za-z0-9_-]*'
    fragment=r'#'+part+'(?:/'+part+')*'
    paths=[
        r'(?:\./|\.\./Pip-Strategies/)?'+part+r'\.html',
        r'\.\./\.\./work/pip-lab-v1/(?:pulse33|desks33|news33|world33|live33)/(?:'+part+r'/)+(?:Review|Report|Screen)\.md',
        r'\.\./\.\./work/pip-lab-v1/desks33/(?:operator/Team|ticket/Assumptions)\.json',
    ]
    if re.fullmatch(fragment,href) or any(re.fullmatch(p+'(?:'+fragment+')?',href) for p in paths):
        need('target' not in fields,'unexpected local target')
        return 'fragment' if href.startswith('#') else 'local'
    need(href.startswith('https://') and href.isascii() and
         not re.search(r'[\x00-\x20\x7f\\<>"\x27]',href),'unsafe destination')
    need(re.fullmatch(r'[A-Za-z0-9.-]+\.[A-Za-z]{2,}',urlsplit(href).netloc),'invalid host')
    need(fields.get('target')=='_blank' and set(fields.get('rel','').lower().split())==
         {'noopener','noreferrer'},'external anchor isolation')
    return 'https'


class Document(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_head=False
        self.body=False
        self.meta={}
        self.sheets=[]
        self.scripts=[]
        self.packets=0
        self.active=None
        self.ids=set()
        self.links=Counter()
        self.local=[]

    def handle_starttag(self, tag, attrs):
        fields=dict(attrs)
        need(len(fields)==len(attrs),'duplicate attribute')
        need(tag not in ('base','form','link','img','image','picture','audio','video','source','track',
                         'iframe','frame','frameset','portal','object','embed','applet','fencedframe','use',
                         'foreignobject','animate','animatetransform','set','template','math','xmp','plaintext'),
             'unexpected active element')
        for key,value in attrs:
            need(not key.startswith('on') and key not in
                 ('style','src','source','srcset','srcdoc','data','background','poster','ping','action',
                  'formaction','attributionsrc','xlink:href','manifest','download','nonce','is'),
                 'active attribute')
            if key in ('href','rel','target'):
                need(tag=='a','non-anchor destination')
            if key in ('fill','stroke','filter','mask','clip-path','cursor'):
                styles(value or '')
            if key=='id':
                need(value and value not in self.ids,'duplicate or empty ID')
                self.ids.add(value)
        if tag=='head':
            need(not self.in_head and not self.body,'misplaced head')
            self.in_head=True
        if tag=='meta' and 'http-equiv' in fields:
            equiv=(fields['http-equiv'] or '').lower()
            need(self.in_head and equiv in ('content-security-policy','x-dns-prefetch-control')
                 and equiv not in self.meta,'late, duplicate or active metadata')
            self.meta[equiv]=fields.get('content') or ''
        if tag in ('body','script','style','a'):
            need('content-security-policy' in self.meta,'late or missing CSP')
        if tag=='body':
            need(not self.body and not self.in_head,'misplaced body')
            self.body=True
        if tag=='a':
            href=fields.get('href') or ''
            kind=destination(href,fields)
            self.links[kind]+=1
            if kind=='local':
                self.local.append(href)
        if tag in ('style','script'):
            need(self.active is None and set(fields)<= {'type','id'},'unsupported inline block')
            mime=fields.get('type','')
            need(mime in (('','text/css') if tag=='style' else
                          ('','text/javascript','application/javascript','application/json')),'block type')
            self.active=(tag,mime,[])

    def handle_data(self,data):
        if self.active:
            self.active[2].append(data)

    def handle_endtag(self,tag):
        if tag=='head':
            self.in_head=False
        if tag in ('style','script'):
            need(self.active and self.active[0]==tag,'unmatched inline block')
            _,mime,parts=self.active
            text=''.join(parts)
            if tag=='style':
                styles(text)
                self.sheets.append(text)
            elif mime=='application/json':
                json.loads(text)
                self.packets+=1
            else:
                program(text)
                self.scripts.append(text)
            self.active=None


def run(raw: bytes):
    need(type(raw) is bytes,'expected HTML bytes')
    page=Document()
    text=raw.decode('utf8').replace('\r\n','\n').replace('\r','\n')
    need('\x00' not in text,'invalid markup')
    page.feed(text)
    page.close()
    need(page.body and not page.active,'missing body or open script')
    need(page.meta.get('x-dns-prefetch-control','off' if not page.links['https'] else '')=='off',
         'explicit DNS prefetch block needed for external anchors')
    rules=policy(page.meta['content-security-policy'],page.scripts,page.sheets)
    return {'directives':rules,'programs':len(page.scripts),'styles':len(page.sheets),
            'inert_packets':page.packets,'anchors':dict(page.links),'local_targets':page.local}
