"""Reproduce only the dated, sealed reports. All destinations are in this folder."""
from collections import Counter
from datetime import datetime,timezone
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json

HERE=Path(__file__).resolve().parent
FIXED=HERE.parents[1]
STUDY=FIXED/'operator/study'
REVIEW=FIXED/'evidence50/closed/Reviewed.json'
RENDER=HERE.parent/'results/render.py'
EIGHT=HERE.parent/'eight/EightDollars.html'
PIN='b10e511342043274b8a75dea1d08084f94f5b2880621bda1c5e5e4a77a084062'
SEALS='c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8'
digest=lambda raw:sha256(raw).hexdigest()
utc=lambda us:datetime.fromtimestamp(us//1000000,timezone.utc).strftime('%Y-%m-%d %H:%M:%S')


def require(value):
    if not value:
        raise ValueError('Sealed study, approved report or source template differs')


def checked(path,pin):
    data=path.read_bytes()
    require(digest(data)==pin)
    return data


def study():
    seals=json.loads(checked(STUDY/'Seals.json',SEALS))
    require(set(seals)=={'Research.json','Round1.json','Round2.json','Round3.json','Detail.json','Observations.json'})
    blobs={name:checked(STUDY/'one'/name,pin) for name,pin in seals.items()}
    reviewed=checked(REVIEW,PIN)
    raw=blobs['Observations.json']
    obs=json.loads(raw)
    detail=json.loads(blobs['Detail.json'])
    info=json.loads(blobs['Research.json'])
    prof=info['profile']
    require(prof['reference_only'] and prof['equity']==prof['cash']==10 and prof['risk_mode']=='fixed')
    require(not any(prof[k] for k in ('connected','funded','armed','authorized')) and not detail['authorization'])
    cycles=obs['cycles']
    require(len(cycles)==len(detail['screens'])==12)
    require(all(s['health']['state']=='partial' and s['health']['selected']==3 for s in detail['screens']))
    require(utc(cycles[0]['screen_us'])=='2026-12-30 14:35:46' and utc(cycles[-1]['review_us'])=='2026-12-30 14:41:17')
    allrows=[r for c in cycles for r in c['rows']]
    require(len(allrows)==36 and len({x['coin'] for x in allrows})==8)
    require(Counter(x['reason'] for x in detail['diagnostics'])=={'repeat':28,'safety_refused':3,'assigned':5})
    require(Counter(x['kind'] for x in detail['requests'])=={'entry':5,'price':4})
    require(Counter(x['attempt']['method'] for x in allrows if x['attempt'])=={'order':4,'build':1})
    require(all(x['attempt']['event']=='entry_refused' for x in allrows if x['attempt']))
    report=json.loads(reviewed)
    require(report['sha256']==digest(raw) and report['assigned']==5 and not report['breaches'])
    require(not report['unresolved_positions'] and report['market']==[1,4] and report['fresh_sales']==[0,100])
    require(not report['verified_trades'] and not report['credit_added'] and not report['live_authority'])
    observed={(b['round'],g['arm'],g['amount']):g['assigned'] for b in report['rounds'] for g in b['groups'] if g['assigned']}
    require(observed=={(1,'A',500000):1,(1,'A',750000):2,(2,'A',750000):1,(3,'B',500000):1})
    require(len({(r,a) for r,m,a in observed})==len(observed))
    decisions=[d for b in report['rounds'] for g in b['groups'] for d in g['decisions']]
    require(Counter(x['first_code'] for x in decisions)=={'entry_impact':2,'entry_route_refused':1,'entry_wrong_pool':1,'entry_response':1})
    require(all(x['reason']=='entry_refused' and x['status']=='failure' and x['gross_ratio'] is None for x in decisions))
    return raw,reviewed


def change(text,old,new):
    require(text.count(old)==1)
    return text.replace(old,new)


def navigation(page,caption):
    return f'<nav aria-label="Research reports"><a href="{page}">{caption}</a><a href="Roadmap.html">Roadmap</a></nav>'


LINKS="""nav{display:flex;align-items:center;gap:16px;flex-wrap:wrap;font-size:14px}
nav a{display:inline-flex;align-items:center;min-height:38px;color:#94eed6;text-decoration:underline;text-underline-offset:4px;text-decoration-color:#568779}
nav a:hover{color:white}nav a:focus-visible{outline:2px solid #ffcf88;outline-offset:3px;border-radius:3px}
@media(max-width:540px){nav{gap:13px;font-size:13px}}
@media print{nav{display:none}}"""

SUMMARY="""<div class="date"><time datetime="2026-12-30">30 Dec 2026</time> · 14:35:46–14:41:17 UTC</div>
<h1>Five entry checks, no two-way prices</h1>
<div id="summary">
<p>All 12 screens had partial discovery coverage. They recorded 36 slots for 8 distinct coins. The study skipped 28 repeats. Safety checks stopped 3 coins before pricing.</p>
<p>All 5 entry checks were refused, 4 with Order and 1 with Build. No reverse quote was requested. No transactions occurred.</p>
</div>
<div class="limit"><h2>No fair ranking</h2>
<p>No round tested both methods at the same amount. The two 50¢ checks involved different coins in different rounds. The disconnected $10 reference study gives no price for the $8 plan.</p></div>
<div class="reasons"><b>Why the checks stopped</b><p>Two exceeded the price impact limit. One route was refused and one used the wrong pool. One check has no specific reason on record.</p></div>
<h2 class="table-title">Price pairs by round and original amount</h2>"""

SUMMARY_STYLE="""body{background:radial-gradient(ellipse 620px 310px at 12% -5%,#17443d66,transparent),#090e14}
header{padding-bottom:12px}header b{font-size:25px;letter-spacing:-1px}
.date{font-size:14px;margin-top:22px;color:#adc5e5}h1{font-size:clamp(30px,4.2vw,41px);letter-spacing:-.045em;margin:6px 0 13px;text-wrap:balance}
#summary p{font-size:16px}p{text-wrap:pretty}.limit{margin:17px 0 15px;padding:14px 19px;background:#192323;border:1px solid #38564f;border-radius:14px}
.limit h2{font-size:19px;color:#98f0d6}.limit p{margin-bottom:0}.reasons p{margin:3px 0 0}.table-title{font-size:22px;margin:24px 0 8px}
td small{color:#ffc98a}td strong{color:#f1f5ff}th:first-child{width:17%}
@media(max-width:540px){#summary p{font-size:15px}.date{font-size:13px}.limit{padding:13px 14px}.table-title{font-size:20px}th:first-child{width:21%}}
@media print{body{background:white}.limit{background:white;border-color:#ccc}}"""


def documents():
    raw,reviewed=study()
    checked(RENDER,'103318f18681dbf2273725e7f9afb1a226187c12bf35c82ec1d168f874d721cc')
    rendered=run_path(str(RENDER))['render'](raw,reviewed)
    price=change(rendered,'</style>',LINKS+SUMMARY_STYLE+'</style>')
    price=change(price,'<title>Neutral reference record · Two-way price checks</title>','<title>Pip · Price comparison · 30 December 2026</title>')
    price=change(price,'<span>Neutral reference record</span></header><h1>Two-way prices by size</h1>',
                 navigation('EightDollars.html','The $8 test')+'</header>'+SUMMARY)
    price=change(price,'Each fraction shows timely buy and sell quotes over all cases assigned at the original USDC amount. Missing results stay in that count. Repeats and denied preflights stay outside it.',
                 'Each fraction counts timely buy and sell pairs out of the checks assigned at that size. No assignments means the method had no case at that size in that round.')
    price=change(price,'Freshness refers to the recorded follow-up. Late includes expired quotes and timeouts.',
                 'None of the five results was late or missing. The safety stops and repeats are outside the fractions.')
    eight=checked(EIGHT,'4951316f04317efdf1165b1b72e005209292757a336ae4e6bb15470242bdfa57').decode()
    eight=change(eight,'</style>',LINKS+"""
header{gap:8px 20px;flex-wrap:wrap;padding:6px 0}header nav{margin-left:auto}
@media(max-width:730px){header nav{order:3;flex-basis:100%;margin:-4px 0 0}header p{margin-left:auto}} 
</style>""")
    eight=change(eight,'</header>',navigation('PriceComparison.html','Price comparison')+'</header>')
    eight=eight.replace('pending','study')
    eight=change(eight,'Completed · 12 watch-only scans','Earlier · 12 watch-only scans')
    eight=change(eight,'Reference study · Pending · Not counted','Closed · 12 reference screens')
    eight=change(eight,'The Order and Build comparison checks whether both prices arrive in time at each size. A 0.75% Build quote cannot replace the required 50¢ Order evidence.',
                 'All 5 entry checks in the separate $10 study were refused. No round tested both methods at the same amount. This adds no market checks or paper sales.')
    return {'PriceComparison.html':price,'EightDollars.html':eight}


if __name__=='__main__':
    for name,html in documents().items():
        (HERE/name).write_bytes(html.encode())
        print(name,digest(html.encode()))
