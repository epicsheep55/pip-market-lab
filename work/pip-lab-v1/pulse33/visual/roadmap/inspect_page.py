"""Read-only inspection of local candidate bytes against the frozen roadmap and its intended path."""
from html.parser import HTMLParser
from html import unescape
from urllib.parse import unquote,urlsplit
from hashlib import sha256
from pathlib import Path
import json,re

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[4]
PUBLIC=ROOT/'outputs/Pip-Strategies'
CANONICAL=PUBLIC/'Roadmap.html'
OLD=HERE/'Legacy-92ee818d.txt'
PIN='92ee818dc74727be8464cff665deb439947dc8126ef0d1ee23acb02262117b0e'
RATIOS=[(1,4),(0,1),(0,1),(0,100),(0,4),(None,None)]
LAB=HERE.parents[2]

def digest(x):return sha256(x).hexdigest()

def local_target(ref):
    assert isinstance(ref,str) and ref
    parsed=urlsplit(ref)
    assert not(parsed.scheme or parsed.netloc or parsed.query)and not parsed.path.startswith(('/','\\')),ref
    path=unquote(parsed.path)
    assert not any(c in path for c in ('\\',':','\r','\n','\0')),ref
    if not path:
        assert parsed.fragment
        return CANONICAL
    target=(PUBLIC/path).resolve()
    assert target in [ROOT/'PLAN.md',ROOT/'TASKS.md']or target.is_relative_to(LAB)or target.is_relative_to(ROOT/'outputs'),ref
    assert target.suffix.lower() in ['.md','.html','.json','.txt','.csv']and target.is_file(),ref
    return target

class Local(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids=set();self.links=[];self.policies=[];self.labels=[];self.scripts=[]
    def handle_starttag(self,tag,attrs):
        assert tag not in ('object','audio','video','img','iframe','embed','base','link','form','image','use','foreignobject','animate','set','frame','source')
        a=dict(attrs)
        assert len(a)==len(attrs)
        for name,value in attrs:
            assert not name.startswith('on')and name not in ('action','src','srcset','srcdoc','ping','target','xlink:href','formaction','background','poster','data'),(name,tag)
            if name=='style':assert not re.search(r'url\(|@import|image-set|\\',value,re.I)
        if tag=='script':self.scripts.append(a)
        if 'href'in a:
            assert tag=='a'
            self.links.append(a['href'])
        if 'id'in a:
            assert a['id'] not in self.ids,a['id']
            self.ids.add(a['id'])
        if 'aria-labelledby'in a:self.labels.extend(a['aria-labelledby'].split())
        if 'aria-controls'in a:self.labels.extend(a['aria-controls'].split())
        if tag=='meta'and 'http-equiv'in a:
            assert a['http-equiv'].casefold()=='content-security-policy'
            self.policies.append(a['content'])
    def inspect(self,text):
        self.feed(text);self.close()
        assert len(self.policies)==1 and len(self.scripts)==1
        policy=self.policies[0]
        assert set(["default-src 'none'","form-action 'none'","base-uri 'none'"])<={x.strip()for x in policy.split(';')}
        assert not re.search(r'(?i)https?:|unsafe-eval|data:|\*',policy)
        assert not set(self.labels)-self.ids,set(self.labels)-self.ids
        for style in re.findall(r'<style[^>]*>(.*?)</style>',text,flags=re.S|re.I):
            assert not re.search(r'url\s*\(|@import|image-set|\\',style,re.I)
        return self

def extract(raw):
    text=raw.decode('utf8').replace('\r\n','\n')
    assert '\ufffd'not in text
    static=Local().inspect(text)
    script,=re.findall('<script[^>]*>(.*?)</script>',text,re.S|re.I)
    marker='const model='
    assert script.count(marker)==1
    before,remaining=script.split(marker,1)
    model,end=json.JSONDecoder().raw_decode(remaining)
    assert '<'not in remaining[:end]
    tail=remaining[end:]
    assert not re.search(r'\b(?:fetch|WebSocket|XMLHttpRequest|EventSource|navigator|indexedDB|sessionStorage|localStorage|location|cookie|postMessage|sendBeacon|eval|Function|innerHTML|outerHTML|open\s*\(|import\s*\()',before+tail)
    return static,model,digest((before+tail).encode()),tail.startswith(';\nconst get=')

def report(raw,expected=None):
    original=OLD.read_bytes()
    assert digest(original)==PIN
    sha=digest(raw)
    if expected:assert re.fullmatch('[a-fA-F0-9]{8,64}',expected) and sha.startswith(expected.lower())
    base,earlier,program,legacy=extract(original)
    doc,current,code,reader=extract(raw)
    assert base.links and set(base.links)<=set(doc.links),'Original HTML link lost'
    assert current['links'].items()>=earlier['links'].items(),'Existing link name or value changed'
    links=set(doc.links)|set(current['links'].values())
    for link in links:
        target=local_target(link)
        parsed=urlsplit(link)
        if parsed.fragment and target==CANONICAL:assert unquote(parsed.fragment) in doc.ids
    assert len(current['steps'])==6
    scores=[(r.get('gone'),r.get('n'))for r in current['steps']]
    assert scores==RATIOS,scores
    for row in current['steps']:assert row['link']in current['links']and len(row['todo'])>0
    baseline_links=set(base.links)|set(earlier['links'].values())
    result={'sha256':sha,'prior_sha256':PIN,'links':sorted(links),'additional_links':sorted(links-baseline_links),
       'dynamic_link_keys':len(current['links']),'static_anchors':len(doc.links),'prior_destinations':len(baseline_links),
       'legacy_delimiter_preserved':reader,'same_program':program==code,'program_without_model':code,
       'model_changes':sorted(k for k in set(earlier)|set(current)if earlier.get(k)!=current.get(k)),
       'scores':scores,'input_bytes':len(raw)}
    return result,current

def incoming():
    paths=[]
    for file in sorted((ROOT/'outputs').glob('Pip-*/*.html')):
        if file==CANONICAL:continue
        raw=file.read_bytes()
        if b'roadmap.html' not in raw.lower():continue
        refs=re.findall(r'''["']([^"'\r\n]{0,85}Roadmap\.html(?:#[^"'\r\n]+)?)["']''',raw.decode('utf8'),re.I)
        hits=[p for p in refs if (file.parent/unquote(urlsplit(p).path)).resolve()==CANONICAL]
        if hits:paths.append({'from':file.relative_to(ROOT).as_posix(),'refs':hits})
    return paths

if __name__=='__main__':
    meta,_=report(OLD.read_bytes())
    print(json.dumps(dict(source=meta,incoming=incoming()),indent=2))
