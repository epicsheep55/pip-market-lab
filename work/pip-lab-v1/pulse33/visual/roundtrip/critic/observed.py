"""Independent structural replay for the first authorized Pulse draft. Standard library only."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import re

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
PUBLIC=HERE.parents[5]/'outputs'/'Pip-Desk'
ORIGINAL=HERE.parent/'eec861ee'/'Pulse.html'
BASE=run_path(str(HERE/'verify.py'))
ROUTES=BASE['ROUTES']
need=BASE['need']
MISS=json.loads((HERE/'MissedMenu.json').read_text('utf8'))
PROGRAM='cf185a28d02c274801e845053be6e96990ed9757c6140eb9d2497954dda0fda5'


class AllSections(BASE['Controls']):
    """Inspect markup exposed by the five tab selections and six source-link moves."""
    def __init__(self):
        super().__init__()
        self.sections={}
        self.menu=[]
        self.panels={}

    def handle_starttag(self,tag,attrs):
        fields=dict(attrs)
        key=fields.get('id','')
        if tag=='section':
            self.sections[key]='hidden' in fields
        if tag=='section' or (tag=='a' and key.startswith('source-')):
            attrs=[(k,v) for k,v in attrs if k!='hidden']
        parent=next((x['a'].get('id') for x in reversed(self.stack) if x['tag']=='section'),None)
        if key:
            self.panels[key]=parent
        in_menu=any(x['tag']=='nav' for x in self.stack)
        super().handle_starttag(tag,attrs)
        if tag=='a' and in_menu:
            self.menu.append(self.actions[-1])


def inspect(raw,check_files=False):
    basic=BASE['run'](raw)
    doc=AllSections()
    html=raw.decode('utf8')
    doc.feed(html)
    doc.close()
    menu=[]
    for item in doc.menu:
        need(not item['hidden'] and doc.named(item),'disabled or unnamed menu link')
        menu.append(item['a']['href'])
    need(Counter(menu)==Counter('#'+key for key in ROUTES),'primary menu is incomplete or duplicated')
    need(doc.sections=={key:key!='overview' for key in ROUTES},'initial section visibility')
    need(doc.panels.get('twse')=='prices','wrong price-table parent')
    counts=Counter()
    for node in doc.actions:
        if node['hidden']:
            continue
        attrs=node['a']
        need(doc.named(node) and attrs.get('tabindex','0')=='0','unreachable control or anchor')
        if node['tag']=='a':
            dest=attrs['href']
            if dest.startswith('#'):
                need(dest in menu+['#twse'] and dest[1:] in doc.targets,'unroutable fragment')
            continue
        counts[node['tag']]+=1
        if node['tag']=='input':
            need(attrs.get('type') in ('search','range'),'unreviewed input')
        if node['tag']=='button':
            need(attrs.get('type')=='button','nonlocal action')
    need(counts=={'input':3,'select':5,'button':8},'control inventory changed')
    need(len(doc.scripts)==1,'unexpected program count')
    js=''.join(doc.scripts[0]['text'])
    need(sha256(js.encode()).hexdigest()==PROGRAM,'program needs another source review')
    for phrase in ["routesMenu=list('nav a')", "if(inTable)r='prices'", "if(!routes.includes(r))r='overview'",
                   "for(const key of routes)$(key).hidden=key!==r", "addEventListener('hashchange',route)",
                   "const anchors=data.cases.map((r,i)=>$('source-'+i))", 'for(const a of anchors)a.hidden=false']:
        need(phrase in js,'route or evidence behavior changed')
    script_data=json.loads(re.search(r'<script type="application/json" id="package">(.*?)</script>',html,re.S)[1])
    evidence={'source-'+str(i) for i in range(len(script_data['cases']))}
    need({k for k in doc.targets if k.startswith('source-')}==evidence,'orphaned source control')
    links=basic['policy']['local_targets']
    need(basic['policy']['anchors']=={'fragment':14,'local':29},'unexpected static link')
    targets=set()
    for link in links:
        path=link.partition('#')[0]
        need(path in ('Pip.html','Stocks.html') or
             re.fullmatch(r'\.\./\.\./work/pip-lab-v1/pulse33/(?:[a-z0-9_]+/)+Review\.md',path),
             'unknown destination root')
        if check_files:
            target=(PUBLIC/path).resolve()
            need(target.is_relative_to(PUBLIC) or target.is_relative_to(LAB),'outside reviewed roots')
            need(target.is_file(),'missing reference at publication base')
        targets.add(path)
    return {'programs':1,'inert_packets':basic['policy']['inert_packets'],'styles':basic['policy']['styles'],
            'menu':menu,'controls':dict(counts),'links':basic['policy']['anchors'],
            'files':len(targets),'local_file_presence_checked':check_files,
            'source_anchors':len(evidence),'batch_date':script_data['batch_date']}


def run(raw: bytes,check_files=False):
    need(sha256(raw).hexdigest()==MISS['input_sha256'],'select the original frozen version')
    data=inspect(raw,check_files)
    doc=raw.decode('utf8')
    old,new=MISS['replace_first']
    altered=doc.replace(old,new,1).encode()
    need(sha256(altered).hexdigest()==MISS['mutated_sha256'],'changed regression fixture')
    need(BASE['run'](altered)['routes']==MISS['original_gate_routes'],'old observation changed')
    fixtures=[
        (old,new),
        ('<section id="prices" hidden>','<section id="prices">'),
        ('<section id="teams" hidden>','<section id="teams" inert>'),
        ('href="#twse"','href="#twse-missing"'),
        ('type="button" id="nw-prev"','type="submit" id="nw-prev"'),
        ('type="search" id="nw-find"','type="password" id="nw-find"'),
        ('href="Pip.html#news"','href="Pip.html?query=probe"'),
        ('href="Pip.html#teams"','href="//example.invalid/"'),
        ('<nav aria-label=','<nav inert aria-label='),
        ('<a hidden id="source-0"','<a hidden id="source-0" ping="probe"'),
    ]
    for old,new in fixtures:
        need(old in doc,'missing negative fixture')
        try:
            inspect(doc.replace(old,new,1).encode('utf8'))
        except ValueError:
            continue
        raise AssertionError('adverse fixture accepted '+old)
    return dict(data,sha256=MISS['input_sha256'],original_menu_gap_reproduced=True,rejected=len(fixtures))


if __name__=='__main__':
    print(json.dumps(run(ORIGINAL.read_bytes(),True),indent=2))
