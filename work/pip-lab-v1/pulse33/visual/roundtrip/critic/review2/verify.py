"""Second Pulse candidate, source and evidence checks. Read-only Python 3.12."""
from collections import Counter
from hashlib import sha256
from html import unescape
from pathlib import Path
from runpy import run_path
import json
import re

HERE=Path(__file__).resolve().parent
PREVIOUS=run_path(str(HERE.parent/'observed.py'))
BASE=PREVIOUS['BASE']
need=BASE['need']
LAB=PREVIOUS['LAB']
PUBLIC=PREVIOUS['PUBLIC']
FROZEN=HERE.parents[1]/'review2'/'Pulse.html'
SHA='6982ecd62e4821b1db129004b6381bede07b5f3dbc5e85e4c9b90eb5130f0d44'
PROGRAM='a3ed9631e745b8ca5532dc74ce844ca1c6b976f4706ef79698bc09711cb72678'


def visible(text):
    return ' '.join(unescape(re.sub('<[^>]+>',' ',text)).split())


def blocks(html):
    packet,js=re.findall(r'<script[^>]*>(.*?)</script>',html,re.S)
    return json.loads(packet),js


def controls(raw):
    result=BASE['run'](raw)
    dom=PREVIOUS['AllSections']()
    dom.feed(raw.decode('utf8'))
    dom.close()
    menu=Counter(a['a']['href'] for a in dom.menu if not a['hidden'] and dom.named(a))
    need(menu==Counter('#'+r for r in BASE['ROUTES']),'duplicate or missing menu entry')
    need(dom.sections=={k:k!='overview' for k in BASE['ROUTES']},'initial state')
    need(dom.panels.get('twse')=='prices','market table anchor')
    buttons=Counter()
    for node in dom.actions:
        if node['hidden']:
            continue
        need(dom.named(node) and node['a'].get('tabindex','0')=='0','accessible control')
        if node['tag']!='a':
            buttons[node['tag']]+=1
        elif node['a']['href'].startswith('#'):
            need(node['a']['href'] in menu or node['a']['href']=='#twse','unknown same-file route')
    need(buttons=={'button':8,'input':3,'select':5},'control inventory')
    links=result['policy']['local_targets']
    need(result['policy']['anchors']=={'local':33,'fragment':14},'links changed')
    files=set()
    for target in links:
        local=target.partition('#')[0]
        need(local in ('Pip.html','Stocks.html') or re.fullmatch(
            r'\.\./\.\./work/pip-lab-v1/pulse33/(?:[a-z0-9_]+/)+Review\.md',local),'untrusted link')
        path=(PUBLIC/local).resolve()
        need((path.is_relative_to(LAB) or path.is_relative_to(PUBLIC)) and path.is_file(),'missing reference')
        files.add(path)
    return dict(anchors=result['policy']['anchors'],reports=len(files),controls=dict(buttons),routes=len(menu))


def sync(js,original):
    # Prove that the two table hooks and the one repair callback are the only program differences.
    start=js.index('// History restores native inputs')
    suffix=js.index('})();',start)
    extra=js[start:suffix]
    unchanged=js[:start]+js[suffix:]
    for part in ['const repaginate=[];\n',
                 ' repaginate.push(()=>{if(!select.value)select.selectedIndex=0;update()});\n']:
        need(unchanged.count(part)==1,'table repair hook')
        unchanged=unchanged.replace(part,'')
    need(unchanged==original,'unreviewed executable change')
    pos=0
    for fragment in ['for(const f of repaginate)f();','position=Number(range.value);',
                     "for(const id of ['start','rule','fees'])",'selectedIndex<0',
                     'change();','range.value=Math.min(Math.max(0,position),graph.rows.length-1);',
                     'draw();',"window.addEventListener('pageshow',()=>requestAnimationFrame(syncControls));"]:
        pos=extra.index(fragment,pos)+len(fragment)
    need(sha256(js.encode('utf8')).hexdigest()==PROGRAM,'program drift')


def evidence(html,packet,prior):
    markup=html.split('<script',1)[0]
    archive=packet['news']
    need(archive==prior['news'] and packet['tw']==prior['tw'],'inherited data changed')
    labels=Counter(row[6] for row in archive['rows'])
    need(labels=={'Over 7 days':67,'Update only':20,'Check dates':1},'archive date classes')
    totals=archive['summary']
    entries=totals['first']['entries']+totals['second']['entries']
    need(entries==108 and entries-totals['first']['invalid']-totals['second']['overlap_first']==len(archive['rows'])==88,
         'archive total')
    news=re.search(r'<section id="news"[^>]*>(.*?)</section>',markup,re.S)[1]
    text=visible(news)
    packet_news=json.loads((LAB/'routing/paper/Observed.json').read_text('utf8'))
    opening=packet_news['news']
    tags={k:n for k,n in opening['mentions'].items() if n}
    shown=[(k,int(n)) for k,n in re.findall(r'<span>([A-Z]+) <b>(\d+)</b></span>',news)]
    need(len(shown)==6 and dict(shown)==tags and sum(tags.values())==opening['within_24h']==8,
         'trailing-day labels')
    need(opening['source_counts']=={'fiscal.ai':8,'benzinga':0} and
         packet_news['comparison']['since_us_open']==['MSFT'],'provider or session counting')
    later=json.loads((LAB/'robustness/contrast/Evidence.json').read_text('utf8'))
    movers=[r for r in later['records'].values() if r['group']=='mover']
    need(len(movers)==10 and all(r['tags_24h']==0 for r in movers),'mover coverage')
    for phrase in ('8 records · Fiscal.ai','Apple’s two items predated the open.',
                   'GOOG and GOOGL stay separate.', 'one was published during the current US session',
                   'No article was tagged to the ten movers','1 unresolved date','20 No verified release time'):
        need(phrase in text,'missing news distinction '+phrase)
    license_line=re.search(r'<details class="license">(.*?)</details>',markup,re.S)[1]
    source=(LAB/'validation/Review.md').read_text('utf8')
    for term in ('Securities and Futures Bureau, Financial Supervisory Commission, Executive Yuan, R.O.C. (2026).',
                 'After-hours information Stock daily transaction information (Taiwan Stock Exchange), '
                 'dataset 11549, version 2026-12-30','Open Government Data License v1.0','https://data.gov.tw/en/license'):
        need(term in source and term in visible(license_line),'missing Taiwan credit')
    need('Later price pending' in markup and 'The observed quotes do not establish a fill.' in markup,
         'pending outcome')
    need('opportunity/paper/opening/Review.md' in markup and 'routing/paper/Review.md' in news,
         'missing evidence')
    mismatch=('dataset/Review.md">Source limits' in markup and
              'Alpaca' not in (LAB/'dataset/Review.md').read_text('utf8'))
    return dict(issuer_rows=len(archive['rows']),issuer_dates=dict(labels),provider_tags=tags,
                current_session=packet_news['comparison']['since_us_open'],movers_with_tags=0,
                taiwan_version='2026-12-30',
                issue='US card Source limits links to earlier public tests' if mismatch else None)


def run(raw: bytes):
    need(sha256(raw).hexdigest()==SHA,'expected the frozen 6982ecd6 version')
    html=raw.decode('utf8')
    packet,js=blocks(html)
    prior,original=blocks(PREVIOUS['ORIGINAL'].read_text('utf8'))
    routes=controls(raw)
    sync(js,original)
    facts=evidence(html,packet,prior)
    rejected=0
    for left,right in [
        ("for(const f of repaginate)f();",""),
        ('range.value=Math.min(Math.max(0,position),graph.rows.length-1);','range.value=0;'),
        ("'pageshow'","'load'"),
        ('requestAnimationFrame(syncControls)','syncControls()'),
        ('const repaginate=[];', 'const repaginate=[]; localStorage.clear();'),
    ]:
        need(js.count(left)==1,'adverse mutation target')
        try:
            sync(js.replace(left,right),original)
        except ValueError:
            rejected+=1
        else:
            raise AssertionError('accepted altered repair')
    return dict(sha256=SHA,reviewed_script=PROGRAM,controls=routes,facts=facts,rejected=rejected)


if __name__=='__main__':
    print(json.dumps(run(FROZEN.read_bytes()),indent=2))
