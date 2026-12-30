"""Check Pulse navigation, policy, fallback, labels, and saved source credits offline."""
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from html import unescape
from pathlib import Path
from runpy import run_path
import json
import re

HERE=Path(__file__).resolve().parent
EARLIER=run_path(str(HERE.parent/'observed.py'))
BASE=EARLIER['BASE']
need=BASE['need']
LAB=EARLIER['LAB']
PUBLIC=EARLIER['PUBLIC']
FROZEN=HERE.parents[1]/'review3'/'Pulse.html'
SECOND=HERE.parents[1]/'review2'/'Pulse.html'
ORIGINAL='8b9da8da58643f6d162b6acae304ec1a4f2ed6d1a7c5a5c6e4b119e9ee17d34d'
SCRIPT='593f2bdec6ef4f4b22a3306495ecc701b99d6c3c4e25858ce003b8b061910793'


def visible(text):
    return ' '.join(unescape(re.sub('<[^>]+>',' ',text)).split())


def packet(html):
    return re.search(r'<script type="application/json" id="package">(.*?)</script>',html,re.S)[1]


def inspect(raw):
    base=BASE['run'](raw)
    html=raw.decode('utf8')
    doc=EARLIER['AllSections']()
    doc.feed(html)
    doc.close()
    nav=[n['a']['href'] for n in doc.menu if doc.named(n) and not n['hidden']]
    need(Counter(nav)==Counter('#'+x for x in BASE['ROUTES']),'menu routes')
    need(doc.sections=={r:r!='overview' for r in BASE['ROUTES']},'initial visibility')
    need(doc.panels.get('twse')=='prices','Taiwan navigation')
    controls=Counter()
    for item in doc.actions:
        if item['hidden']:
            continue
        need(item['a'].get('tabindex','0')=='0' and doc.named(item),'unreachable control')
        if item['tag']=='a':
            href=item['a']['href']
            if href.startswith('#'):
                need(href in nav+['#twse'],'unknown section')
        else:
            controls[item['tag']]+=1
    need(controls=={'input':4,'button':8,'select':5},'control set')
    css='\n'.join(re.findall(r'<style>(.*?)</style>',html,re.S))
    focused=re.findall(r'([^{}]*:focus-visible[^{}]*)\{([^}]+)\}',css)
    for tag in ('a','button','input','summary','select'):
        need(any(tag+':focus-visible' in selector and 'outline:' in rules and 'outline:none' not in rules
                 for selector,rules in focused),'missing keyboard focus style')
    for panel in re.findall(r'<summary>(.*?)</summary>',html,re.S):
        need(visible(panel),'unnamed disclosure')
    slider=doc.targets['friction']['a']
    need(slider.get('type')=='range' and
         [slider.get(x) for x in ('min','max','step','value')]==['0','20','0.1','5'],'fee slider bounds')
    need('friction' in doc.labels and 'Extra cost each way' in ''.join(doc.labels['friction']['text']),
         'fee slider label')
    need(doc.targets['fee-label']['a']['for']=='friction','visible value association')
    need(doc.targets['friction-plot']['a'].get('aria-label'),'price plot accessible name')
    js=''.join(doc.scripts[0]['text'])
    for marker in ["$('friction').addEventListener('input',friction)",
                   "$('friction').setAttribute('aria-valuetext',$('fee-label').textContent+' each side')",
                   "function syncControls(){\n friction();","requestAnimationFrame(syncControls)",
                   "txt($('workers'),String(data.jobs.length)"]:
        need(marker in js,'control update')
    need(sha256(js.encode()).hexdigest()==SCRIPT,'program needs source review')
    targets=set()
    for link in base['policy']['local_targets']:
        dest=link.partition('#')[0]
        need(dest in ('Pip.html','Stocks.html') or re.fullmatch(
            r'\.\./\.\./work/pip-lab-v1/pulse33/(?:[a-z0-9_-]+/)+Review\.md',dest),
             'unreviewed document path')
        path=(PUBLIC/dest).resolve()
        need((path.is_relative_to(LAB) or path.is_relative_to(PUBLIC)) and path.is_file(),'reference unavailable')
        targets.add(path)
    return dict(routes=len(nav), controls=dict(controls), files=len(targets),
                links=base['policy']['anchors'],disclosures=len(re.findall('<summary>',html)))


def content(html,data):
    pre=html.split('<script',1)[0]
    fallback=re.search(r'<noscript>(.*?)</noscript>',pre,re.S)[1]
    need('JavaScript' in visible(fallback) and '<a href="Pip.html">' in fallback,'missing fallback return')
    worker_count=int(re.search(r'<strong id="workers">\s*(\d+)',pre)[1])
    jobs=data['jobs']
    need(worker_count==len(jobs)==len({j[0] for j in jobs}) and worker_count>0,'script-disabled job count')
    need('0 real orders' in visible(pre) and 'No orders or background updates' in visible(pre),'offline notices')
    need('IEX snapshot' in pre and 'IEX connected' not in pre and
         'dataset/Review.md">Earlier public tests' in pre and
         'opportunity/paper/opening/Review.md">Independent quote checks' in pre,'earlier source attribution')
    need('the entry check returned eight articles' in pre and 'current US session' in pre and
         'Fiscal.ai' in pre and 'GOOG and GOOGL stay separate.' in pre,'news source scope')
    old=json.loads(packet(SECOND.read_text('utf8')))
    need(data['news']==old['news'] and data['tw']==old['tw'],'archive drift')
    proof=json.loads((LAB/'operator/paper/history/Result.json').read_text('utf8'))
    need(proof['feed']=='SIP historical' and proof['symbol']=='AAPL' and
         proof['orders']==0 and proof['research_only'],'historical evidence scope')
    pairs=[[p['day'],p['entry']['ask'],p['exit']['bid']] for p in proof['pairs']]
    need(data['apple']==pairs and len(pairs)==proof['observations']==20,'20 original pairs')
    need('Apple was chosen using a later screen' in pre and 'outside the 80¢ cap' in pre and
         'No money was reinvested or withdrawn' in pre,'historical qualifications')
    ratios=[Decimal(bid)/Decimal(ask) for _,ask,bid in pairs]
    breakeven=(sum(ratios)-len(pairs))/(sum(ratios)+len(pairs))*100
    need('about '+format(breakeven,'.3f')+'%' in pre,'break-even wording')
    return dict(fallback_count=worker_count,historical_pairs=len(pairs),feed=proof['feed'],
                historical_breakeven_percent=format(breakeven,'.3f'),
                fallback_mentions_tabs=bool(re.search(r'\b(?:sections|tabs|navigation)\b',visible(fallback),re.I)))


def run(raw: bytes):
    html=raw.decode('utf8')
    markup=inspect(raw)
    evidence=content(html,json.loads(packet(html)))
    return {'sha256':sha256(raw).hexdigest(),'markup':markup,'source_and_defaults':evidence}


def challenge(raw: bytes):
    html=raw.decode('utf8')
    body=packet(html)
    data=json.loads(body)
    n=len(data['jobs'])
    data['jobs'].append(['synthetic additional task',1])
    extra=html.replace(body,json.dumps(data,ensure_ascii=False,separators=(',',':')),1)
    matching=extra.replace(f'id="workers">{n} ',f'id="workers">{n+1} ',1)
    need(run(matching.encode())['source_and_defaults']['fallback_count']==n+1,'incremental count')
    rejected=0
    for bad in [extra,
                html.replace('for="friction"','for="another"',1),
                html.replace('id="friction" min=','id="friction" tabindex="-1" min=',1),
                html.replace('step="0.1"','step="1"',1),
                html.replace('IEX snapshot','IEX connected',1),
                html.replace('Earlier public tests','Source limits',1),
                html.replace('href="#prices"','href="#teams"',1),
                html.replace('href="Pip.html">Back to the research desk','href="Stocks.html">Back to the research desk',1),
                html.replace('<a href="Pip.html"','<a ping="probe" href="Pip.html"',1)]:
        need(bad!=html,'fixture drift')
        try:
            run(bad.encode())
        except ValueError:
            rejected+=1
        else:
            raise AssertionError('mutation accepted '+str(rejected))
    return dict(matched_extra_job_fixture=True,rejected=rejected)


if __name__=='__main__':
    raw=FROZEN.read_bytes()
    need(sha256(raw).hexdigest()==ORIGINAL,'expected the original third candidate')
    print(json.dumps({'observed':run(raw),'synthetic':challenge(raw)},indent=2))
