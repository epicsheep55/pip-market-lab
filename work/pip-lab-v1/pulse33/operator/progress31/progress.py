"""As-of progress from dated evidence. No network, credentials, orders or live reader."""
from pathlib import Path
from hashlib import sha256
from datetime import datetime,timedelta,timezone
import json,runpy,re,sys

HERE=Path(__file__).resolve().parent
OP=HERE.parent
ROAD=OP/'roadmap'
YR=OP/'yearend'
TW=OP.parent/'validation'
FREEZE='be4ea6a826e3a8d9b835102221f8563d9a63b945a1ae41d84f9d521c4ab36d4a'
def require(ok):
    if not ok:raise ValueError('progress evidence changed')
def digest(p):return sha256(p.read_bytes()).hexdigest()
def load(p):return json.loads(p.read_bytes())
def evidence(tag):
    info=load(HERE/(tag+'.json'))
    require(info['id']==tag and info['orders']==0)
    require(info['asof'].endswith('Z'))
    dated=datetime.fromisoformat(info['asof'])
    require(dated>=datetime.fromisoformat('2026-12-30T21:38:11Z'))
    frozen=load(YR/'Frozen.json')
    require(digest(YR/'Frozen.json')==FREEZE and all(digest(YR/p)==h for p,h in frozen['files'].items()))
    proof=load(YR/'Preflight.json')
    require(proof['tests']==len(proof['checks'])==75 and proof['fictional_only'] is True and
            proof['market_calls']==proof['orders']==0 and len(frozen['files'])==18)
    basket=TW/'portfolio/Result.json'
    baseline=load(basket)
    require(digest(basket)=='32ec8bb41c69870cc82d30590b5dae13d15abe17027e1388f77a31954800ba5b')
    require(baseline['eligible']==1075 and len(baseline['picks'])==10 and baseline['orders']==0)
    require(dated<datetime.fromisoformat('2026-12-31T08:00:00Z'))
    out=dict(**info,tests=proof['tests'],fixed=0,readings=0,news=0,closes=0,cohort=10,
             us_freeze=FREEZE,tw_selection=digest(basket),controls=digest(YR/'Preflight.json'))
    if tag not in ('dec31a','dec31b'):
        out['sprint']=runpy.run_path(str(HERE/'sprint.py'))['report'](info['asof'])
    return out
def local(iso):
    return datetime.fromisoformat(iso).astimezone(timezone(timedelta(hours=2)))
def render(doc,d,card,row,prefix):
    u=d['progress31']
    require(u==evidence(u['id']) and d['gates']==[[1,4],[0,1],[0,1],[0,100],[0,4],None])
    require(d['orders']==d['orders_eligible']==d['later']['orders']==d['later']['hits']==0)
    date=local(u['asof']).strftime('%d %b %Y · %H:%M')
    lead='Step 1 of 6. We still need a fresh market that both risk checks approve. No strategy has proved it can repeatedly grow $8 after costs.'
    lab=prefix+'operator/yearend/'
    taiwan=prefix+'validation/portfolio/'
    cards=card('$8 goal · Step 1','Market checks',*d['gates'][0],'Next, verify both risk approvals on the same fresh market.',False)
    cards+=card('$8 goal · Step 4','Verified paper sales',*d['gates'][3],'One rule needs 100 completed simulated buys and sales.',False)
    cards+=card('$40k simulation','$4,000 months',d['later']['hits'],d['later']['tested'],'The strongest stock strategy averaged +$288.55 a month after costs.',True)
    cards+=card('US data · Software','Offline reader tests',u['tests'],75,'Checks for missing prices, fees and news timing. No trades counted.',True)
    prior=row('Alpaca readings',d['stock_reads'],6,'The 20:32 UTC opening was missed. No later price can fill it.')
    prior+=row('Timed intervals',d['complete_intervals'],3,'Two intervals had readings on both ends.')
    label='Next check at 10:00 in Israel'
    tw='All ten stocks were chosen on December 30. The next closing prices are due for review at 10:00 Israel time.'
    us='The first observation is planned for 17:00 Israel time. The second at 22:00 requires a valid first reading with enough shares.'
    tag='One company with a qualifying news mention and a different company without one on this feed. We need both sets of prices.'
    names='Apple, Amazon, Alphabet and Nvidia each need a fresh opening ask and a later bid for all the original shares.'
    progress=row('Taiwan closes',u['closes'],u['cohort'],tw)+row('US readings',u['readings'],2,us)
    progress+=row('News pair',u['news'],1,tag)+row('Fixed stocks',u['fixed'],4,names)
    banner=f"""<div class="pu-grid">{cards}</div>
<p class="pu-fine">Updated {date} Israel time · The 25% covers the first checklist only. The software tests use fictional data.</p>
<details class="pu-details" id="dec31-study"><summary>December 31 price checks &nbsp; <span class="pu-badge">{label}</span></summary><div class="pu-body">
{progress}
<p class="pu-note"><b>Waiting for prices.</b> The empty bars here mean the data has yet to arrive. The $8 stock model keeps its cash. No order has been placed in either study.</p>
<div class="pu-links"><a href="{taiwan}Review.md">Taiwan selection ↗</a><a href="{lab}Plan.md">US study rules ↗</a><a href="{lab}Preflight.json">75 test results ↗</a></div></div></details>
"""
    start=doc.index('<div class="pu-grid">')
    stop=doc.index('<div class="pu-links" aria-label="Newest stock reports">',start)
    doc=doc[:start]+banner+doc[stop:]
    target='<div class="pu-line"><b>$4,000 months</b>'
    require(doc.count(target)==1)
    i=doc.index(target)
    doc=doc[:i]+doc[doc.index('</p></div>',i)+len('</p></div>'):]
    old='<div class="pu-line"><b>Paper connections</b>'
    require(doc.count(old)==1)
    doc=doc.replace(old,prior+old)
    doc=doc.replace('Stock research &nbsp;', 'December 30 stock checks &nbsp;')
    doc=doc.replace('New stock examples','Stock examples')
    if 'sprint' in u:
        doc=runpy.run_path(str(HERE/'sprint.py'))['render'](doc,u)
    require(doc.count('role="progressbar"')==20 and doc.count('class="pu-details"')==5 and doc.count('<details')==16)
    return doc,lead
def register(label):
    require(re.fullmatch('dec31[a-z]{1,3}',label))
    require(not any((TW/k).exists() for k in ('early','late')) and not any(YR.glob('*.started')))
    t=datetime.now(timezone.utc)
    require(t<datetime.fromisoformat('2026-12-31T08:00:00Z'))
    d=dict(id=label,asof=t.isoformat(timespec='seconds').replace('+00:00','Z'),orders=0)
    with (HERE/(label+'.json')).open('xb') as f:f.write((json.dumps(d,indent=2)+'\n').encode('ascii'))
    print(evidence(label))
if __name__=='__main__':
    require(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    register(sys.argv[1])
