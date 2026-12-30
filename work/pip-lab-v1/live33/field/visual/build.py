"""Static report for the fixed watch-only acceptance sequence. No application imports."""
from pathlib import Path
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import runpy, json

HERE=Path(__file__).resolve().parent
LIVE=HERE.parents[1]
OP=LIVE/'operator'
BASE=LIVE/'visual_roadmap'
FIRST='ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517'
template_hash='9a805d73bb7598ff2a2eab1426e7bd02d23b76cc4b0f892cd520b4a74180751b'
assess=runpy.run_path(str(LIVE/'evidence_gate/gate.py'))['assess']


def fixed(path,checksum):
    raw=path.read_bytes()
    if sha256(raw).hexdigest()!=checksum:
        raise ValueError('Source changed. Review the fixed report input.')
    return raw


def load_first():
    record=json.loads(fixed(OP/'First.json',FIRST))
    result=assess(record['counts'])
    assert record['cycle']==17738 and result['state']=='no_checks' and not result['technical_pass']
    assert record['counts']['requested']==0 and record['counts']['complete']==0
    assert record['vetoed']==record['skipped']==record['counts']['candidates']==3
    assert not record['approved'] and not record['failed'] and record['vote_counts']==[12,12,12]
    return record


def instant(epoch):
    stamp=int((Decimal(str(epoch))*1000).to_integral_value(rounding=ROUND_HALF_UP))
    dt=datetime.fromtimestamp(stamp//1000,timezone.utc)
    return dt.strftime('%H:%M:%S')+f'.{stamp%1000:03d} UTC'


def value(key,text,group='first'):
    return f'<span data-{group}="{key}">{text}</span>'


def stats(items,group='first'):
    return '<dl class="stats">\n'+'\n'.join(f'<div><dt>{label}</dt><dd>{value(key,text,group)}</dd></div>'
           for key,label,text in items)+'\n</dl>'


def replace(source,old,new):
    if source.count(old)!=1:
        raise ValueError('Unexpected template structure')
    return source.replace(old,new,1)


def render(window=''):
    first=load_first()
    c=first['counts']
    n=c['candidates']
    page=fixed(BASE/'template.html',template_hash).decode()
    panel=runpy.run_path(str(BASE/'build.py'))['panel']
    initial=panel('Before release','Cycle 17664','0/3','0/3','0',
                  'Three reports timed out. Pip skipped all three price checks for safety.')
    recovery=panel('Natural recovery','Cycle 17683','2/2','1/2','1',
                   'Pip found both prices for one candidate. A macro veto blocked entry.')
    final=panel('First after release','Cycle '+value('cycle',first['cycle']),
                value('reports',f"{c['reports']}/{n}"),value('checked',f"{c['requested']}/{n}"),
                value('pairs',c['complete']),'All candidates had a veto. Pip skipped every price check, leaving quote availability untested.')
    final=final.replace('<article>','<article id="first-scan">')
    facts=stats([('skipped','Skipped',first['skipped']),('failed','Failed checks',first['failed']),
                 ('vetoed','Vetoed',first['vetoed']),('approved','Approved',first['approved']),
                 ('workers','Workers',c['workers']),('votes','Votes per candidate',' · '.join(map(str,first['vote_counts'])))])
    details=f"""<section id="first-evidence" aria-labelledby="first-label">
<div class="when"><h3 id="first-label">First scan after release</h3>
<p><span>Published {value("published",instant(first["published"]))}</span> <b>·</b> <span>Observed {value("observed",instant(first["at"]))}</span></p></div>
{facts}
<p class="note">All safety reports arrived. There was no risk outage or separate hold. The technical check still needed a current pair.</p>
</section>"""
    edits=[
      ('</style>',(HERE/'field.css').read_text(encoding='utf8')+'\n</style>'),
      ('<time datetime="2026-12-30">30 Dec 2026 · UTC</time>','<div><span class="watch">Watch-only</span> <time datetime="2026-12-30">'+value('date','30 Dec 2026')+'</time></div>'),
      ('Pip found both prices for one candidate, but <strong>a macro veto blocked entry.</strong>',
       'The first scan after release received all three reports. <strong>No candidate reached a price check.</strong>'),
      ('@@SCANS@@','\n'.join([initial,recovery,final])),
      ('</div>\n</section>\n<div class="lower">','</div>\n'+details+'\n</section>\n'+window+'\n<div class="lower">'),
      ('The replay counts repeat penalties after timeouts. These affect which candidates Pip checks again. It shows no recovered trades.',
       'The replay counted repeat labels in 307 timeout reviews. A label can carry over from an earlier review. These counts establish no recovered trades.'),
      ('Fixed report · Each check counts one candidate. Quotes can expire and never authorize a trade.',
       'Watch-only report · No trading permissions changed. A technical check cannot establish a cause or approve a trade.')]
    for old,new in edits:
        page=replace(page,old,new)
    return page


if __name__=='__main__':
    proof=HERE/'first'
    proof.mkdir(exist_ok=True)
    with (proof/'PriceChecks.html').open('x',encoding='utf8',newline='\n') as output:
        output.write(render())
