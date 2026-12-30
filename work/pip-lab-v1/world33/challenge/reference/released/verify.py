"""Compare published listing text with source records, without running dashboard code."""
from hashlib import sha256
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
import json
import re
import unicodedata as ud

ROOT=Path(__file__).resolve().parents[3]
INPUT='09dade6c1ea15d86d413f2af021b76d94026001c866db32d2498b69f8237db21'
RELEASES={
    '06ca7545e5c7fac878c7def34bfa27e1ad5fafff266621ac98163b73ecc00531':(240,10),
    '1907120c35e99aaa3e22f1f6a83ca5e2b635cd56285f3a65dffda6399b900386':(512,12),
}


def data(name,digest):
    b=(ROOT/name).read_bytes()
    assert sha256(b).hexdigest()==digest,name
    return b.decode('utf8')


class Reader(HTMLParser):
    def __init__(self,html):
        super().__init__()
        self.blocks,self.urls=[],[]
        self.active=self.cap=None
        self.feed(html)
        self.close()
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        self.urls.extend(v for k,v in attrs if k in ('href','src','srcset','formaction','action'))
        if tag=='script':
            assert self.active is None
            self.active=[]
            self.blocks.append((a,self.active))
        if tag=='input' and a.get('id')=='search':
            self.cap=int(a.get('maxlength',0))
    def handle_data(self,s):
        if self.active is not None:
            self.active.append(s)
    def handle_endtag(self,tag):
        if tag=='script':
            self.active=None


def strings(v):
    if type(v) is str:
        yield v
    elif isinstance(v,list):
        for item in v:
            yield from strings(item)
    elif isinstance(v,dict):
        for key,item in v.items():
            yield key
            yield from strings(item)


def verify():
    if not __debug__:
        raise RuntimeError('Assertions required')
    original=json.loads(data('operator/Listings.json',INPUT))
    content=(ROOT/'visual/Stocks.html').read_bytes()
    digest=sha256(content).hexdigest()
    assert digest in RELEASES
    page=Reader(content.decode('utf8'))
    (attributes,parts),(active,script)=page.blocks
    assert attributes=={'id':'snapshot','type':'application/json'} and not active
    text=''.join(parts)
    js=''.join(script)
    assert not any(c in text for c in '<>&\u2028\u2029')
    assert "n.textContent=value" in js and "b.dir='auto'" in js and "bidi(r.symbol" in js
    assert 'small(r.name' in js and "field(dl,'Public source',url)" in js
    assert not re.search(r'innerHTML|outerHTML|insertAdjacentHTML|\.href\s*=',js)
    shown=json.loads(text)
    assert shown['mode']==original['mode']=='observed'
    assert len(shown['rows'])==len(original['rows'])==11624
    names,syms=[],[]
    for raw,final in zip(original['rows'],shown['rows'],strict=True):
        for field in ('source','country','venue','name','symbol'):
            assert type(raw[field]) is type(final[field]) and raw[field]==final[field]
        names.append(final['name'])
        syms.append(final['symbol'])
    values=set(strings(shown))
    assert all(not any(ud.category(c) in ('Cc','Cf','Cs') for c in v) for v in values)
    assert all(not re.match(r'^[=+@-]',ud.normalize('NFKC',v).lstrip()) for v in values)
    assert all(not re.search(r'(?i)(?:javascript|data|file|vbscript)\s*:',v) for v in values)
    assert not any(re.search(r'(?i)(https?://|^//)',v) for v in set(strings(shown['rows'])))
    source={s['source']:s for s in original['sources']}
    urls=[]
    removed=0
    for entry in shown['sources']:
        before=source[entry['source']]['sources']
        for x,y in zip(before,entry['sources'],strict=True):
            s=urlsplit(x)
            assert s.scheme=='https' and s.hostname==s.netloc and not s.fragment
            assert y=='https://'+s.netloc+s.path
            urls.append(y)
            removed+=int(bool(s.query))
    assert len(urls)==19 and removed==1
    notes=[urlsplit(link) for s in shown['sources'] for v in strings(s.get('terms'))
           for link in re.findall(r'https?://[^\s<>]+',v)]
    assert len(notes)==1 and notes[0].scheme=='https' and notes[0].netloc=='data.gov.tw'
    assert not notes[0].query and not notes[0].fragment
    assert text.count('https://')==len(urls)+len(notes)
    assert (page.cap,len(page.urls))==RELEASES[digest]
    assert {u for u in page.urls if not u.startswith('#')}==set(original['related'])
    assert all(re.fullmatch(r'(?:#[A-Za-z]+|[A-Za-z]+\.html)',u) for u in page.urls)
    return dict(digest=digest,rows=len(names),exact_fields=len(names)+len(syms),name_changes=0,symbol_changes=0,
                irregular_spaces=sum(' '.join(v.split())!=v for v in names),
                sensitive_names=sum(v!=escape(v) for v in names),
                non_ascii_names=sum(not v.isascii() for v in names),
                zero_prefixed_codes=sum(v.startswith('0') for v in syms),
                query_cap=page.cap,over_query=sum(len(n.encode('utf-16-le'))>page.cap*2 for n in names),
                controls=0,formula_like=0,row_urls=0,provenance_text=len(urls),terms_text=len(notes),
                removed_queries=removed,local_targets=len(page.urls))


if __name__=='__main__':
    print(json.dumps(verify(),sort_keys=True))
