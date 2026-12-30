"""Static audit only. No imports from the dashboard and no generated observations."""
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
import json
import re
import unicodedata as ud

WORLD=Path(__file__).resolve().parents[3]
INPUTS={
    'dataset':'98af5817bced9ad9c9739c2592c3bd0e576c8fa6ff0f0ef6d3a363ba402318b2',
    'opportunity':'7af93726b71227f1a7613e128abcced26df9542bb2940c44d77613cf439ef58b',
    'execution':'ad6549a40514f18a6633a083d594f30ee594009216bac3761da22f51f28d39fe',
}
CLEAN=re.compile(r'[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069\ud800-\udfff]')


class Document(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.blocks, self.links = {}, []
        self.current = self.maxlength = None
        self.feed(text)
        self.close()
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if tag in ('script','style'):
            if a.get('id')=='snapshot':
                assert tag=='script' and a.get('type')=='application/json'
                tag='snapshot'
            assert tag not in self.blocks and self.current is None
            self.current=tag
            self.blocks[tag]=[]
        elif tag=='input' and a.get('id')=='search':
            self.maxlength=int(a.get('maxlength',0))
        elif tag=='a':
            self.links.append(a['href'])
    def handle_data(self, data):
        if self.current:
            self.blocks[self.current].append(data)
    def handle_endtag(self, tag):
        if tag in ('style','script'):
            self.current=None


def inspect_rows(team,digest,cap):
    raw=(WORLD/team/'first/rows.jsonl').read_bytes()
    assert sha256(raw).hexdigest()==digest
    data=[json.loads(line) for line in raw.split(b'\n') if line]
    cells=[r[k] for r in data for k in ('name','symbol')]
    assert all(type(s) is str and s.strip() and len(s)<=512 and not CLEAN.search(s) for s in cells)
    projected=json.dumps(cells,ensure_ascii=False)
    for c in '<>&\u2028\u2029':
        projected=projected.replace(c,'\\u%04x'%ord(c))
    assert json.loads(projected)==cells and '<' not in projected
    return dict(rows=len(data), unchanged=len(cells), non_ascii=sum(not t.isascii() for t in cells),
                hebrew=sum(bool(re.search(r'[\u0590-\u05ff]',t)) for t in cells),
                needs_escaping=sum(any(c in t for c in "<>&'\"") for t in cells),
                zero_prefix=sum(r['symbol'].startswith('0') for r in data),
                whitespace_preserved=sum(' '.join(t.split())!=t for t in cells),
                beyond_query=sum(len(t.encode('utf-16-le'))>cap*2 for t in cells) if cap else 0)


def verify():
    if not __debug__:
        raise RuntimeError('Assertions required')
    files=('render.py','shell.html.in','world.js','world.css','Synthetic.html')
    raw={f:(WORLD/'visual'/f).read_bytes() for f in files}
    render,shell,js,css,demo=(raw[k].decode('utf8').replace('\r\n','\n') for k in files)
    assert 's=CLEAN.sub(" ",x)' in render and 'if s.strip() else None' in render
    assert 'def _text(x,limit=512)' in render and 'r={k:_text(s.get(k)) for k in ("name","symbol"' in render
    assert 'text.translate(' in render and 'snapshot=_safe_json(block)' in render
    assert 'id="snapshot" type="application/json"' in shell and 'dir="auto"' in shell
    assert "b.dir='auto'" in js and 'n.textContent=value' in js and 'small(r.name' in js
    assert "bidi(r.symbol" in js and "field(dl,'Public source',url)" in js and 'innerHTML' not in js
    assert re.search(r'\.company\{[^}]*white-space:\s*pre-wrap',css)
    page=Document(demo)
    blocks={key:''.join(parts) for key,parts in page.blocks.items()}
    assert set(blocks)=={'script','style','snapshot'}
    assert blocks['script'].strip()==js.strip() and blocks['style'].strip()==css.strip()
    assert all(url.startswith('#') or url in ('Companies.html','ThreeDays.html','Lab.html') for url in page.links)
    assert not any(c in blocks['snapshot'] for c in '<>&\u2028\u2029')
    snapshot=json.loads(blocks['snapshot'])
    assert snapshot['mode']=='synthetic' and 'Synthetic preview' in demo
    names=[r['name'] for r in snapshot['rows']]
    rtl=sum(any(ud.bidirectional(c) in ('R','AL') for c in n) for n in names)
    hebrew=sum(bool(re.search(r'[\u0590-\u05ff]',n)) for n in names)
    angles=sum('<' in n or '>' in n for n in names)
    assert len(names)==6000 and rtl==hebrew==1200 and angles==1
    data={team:inspect_rows(team,digest,page.maxlength) for team,digest in INPUTS.items()}
    counts={k:sum(v[k] for v in data.values()) for k in data['dataset']}
    assert counts['rows']==10795 and counts['unchanged']==21590
    assert counts['zero_prefix']==278 and counts['whitespace_preserved']==111
    return dict(originals=counts,by_file=data,query_capacity=page.maxlength,
                separate_demo=dict(rows=len(names),hebrew=hebrew,rtl=rtl,angle_names=angles),
                visual_hashes={k:sha256(v).hexdigest() for k,v in raw.items()})


if __name__=='__main__':
    print(json.dumps(verify(),sort_keys=True))
